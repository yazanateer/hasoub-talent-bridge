"""Ingestion orchestration (external-job-feed 12.5; Requirements 5.3, 5.6, 7.4, 7.5, 7.7,
7.11, 9.7, 10.11, 22.7, 27.4, 27.5).

Runs against the database with committed rows (each Source commits on its own), the
``fixture`` Provider and the fake Normalization client; every row a test makes is
removed afterwards."""

import asyncio
import os
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app import cli
from app.adapters.base import FetchResult, MalformedResponse, SourceConfig
from app.adapters.fixture import BUNDLED_FIXTURES_DIR, FixtureAdapter
from app.clients.ai_matching import UnavailableNormalizationClient
from app.clients.safe_fetch import (
    FetchFailed,
    FetchLimits,
    HostLock,
    HttpSafeFetcher,
    SafeFetcher,
)
from app.core.config import Settings
from app.models.duplicate_flag import DuplicateFlag
from app.models.enums import (
    IngestionRunOutcome,
    IngestionTrigger,
    NormalizationStatus,
    Presence,
    Provider,
    ReviewStatus,
    SourceRunOutcome,
)
from app.models.external_company import ExternalCompany
from app.models.external_job import ExternalJob
from app.models.external_job_history import (
    ExternalJobPresenceHistory,
    ExternalJobReviewHistory,
)
from app.models.external_job_version import ExternalJobVersion
from app.models.external_source import ExternalSource
from app.models.external_source_audit import ExternalSourceAudit
from app.models.ingestion_run import IngestionRun
from app.models.source_approval import SourceApproval
from app.models.source_run import SourceRun
from app.services.ingestion import IngestionService, run_ingestion_locked
from app.services.run_lock import EXTERNAL_JOB_INGESTION_LOCK_KEY
from tests.conftest import requires_db
from tests.external_jobs.builders import esj
from tests.fakes import FakeNormalizationClient

pytestmark = [pytest.mark.integration, requires_db]

SETTINGS = Settings.model_validate(
    {
        "database_url": "postgresql+asyncpg://x:y@db/z",
        "external_job_min_interval_hours": 0,
        "external_job_normalization_concurrency": 2,
    }
)


_GUARDED = (
    "external_job_review_history",
    "external_job_presence_history",
    "external_source_audit",
)


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


class ScriptedAdapter:
    """A fixture-Provider Adapter whose answer per Source is set by the test."""

    def __init__(self) -> None:
        self.answers: dict[str, Any] = {}
        self.calls: list[str] = []

    async def fetch_open_jobs(
        self, source_config: SourceConfig, *, fetcher: SafeFetcher
    ) -> FetchResult:
        self.calls.append(source_config.source_identifier)
        answer = self.answers.get(source_config.source_identifier, [])
        if isinstance(answer, Exception):
            raise answer
        if callable(answer):
            result: FetchResult = await answer(fetcher)
            return result
        return FetchResult(list(answer), [])


class Harness:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self.sessions = sessions
        self.clock = Clock()
        self.normalization = FakeNormalizationClient()
        self.adapter = ScriptedAdapter()
        self.company_ids: list[uuid.UUID] = []
        self.service = self.build()

    def build(
        self, adapter: Any = None, normalization: Any = None, fetcher_factory: Any = None
    ) -> IngestionService:
        kwargs: dict[str, Any] = {}
        if fetcher_factory is not None:
            kwargs["fetcher_factory"] = fetcher_factory
        return IngestionService(
            self.sessions,
            self.clock,
            SETTINGS,
            normalization or self.normalization,
            {Provider.FIXTURE: adapter or self.adapter},
            app_env="dev",
            **kwargs,
        )

    async def source(self, identifier: str | None = None, *, enabled: bool = True) -> uuid.UUID:
        async with self.sessions() as db:
            now = self.clock()
            company = ExternalCompany(
                id=uuid.uuid4(), display_name="Acme", created_at=now, updated_at=now
            )
            source = ExternalSource(
                id=uuid.uuid4(),
                external_company_id=company.id,
                provider=Provider.FIXTURE,
                source_identifier=identifier or f"t-{uuid.uuid4().hex[:12]}",
                enabled=enabled,
                min_interval_hours=0,
                created_at=now,
                updated_at=now,
            )
            db.add_all([company, source])
            await db.commit()
            self.company_ids.append(company.id)
            return source.id

    async def identifier(self, source_id: uuid.UUID) -> str:
        async with self.sessions() as db:
            source = await db.get(ExternalSource, source_id)
            assert source is not None
            return source.source_identifier

    async def run(
        self, source_id: uuid.UUID | None = None, service: IngestionService | None = None
    ) -> Any:
        self.clock.now += timedelta(hours=1)
        return await (service or self.service).run_external_job_ingestion(
            trigger=IngestionTrigger.SCHEDULED, actor_id=None, source_id=source_id
        )

    async def source_runs(self, run_id: uuid.UUID) -> dict[uuid.UUID, SourceRun]:
        async with self.sessions() as db:
            rows = await db.scalars(select(SourceRun).where(SourceRun.ingestion_run_id == run_id))
            return {r.external_source_id: r for r in rows}

    async def versions(self, source_id: uuid.UUID) -> list[ExternalJobVersion]:
        async with self.sessions() as db:
            rows = await db.scalars(
                select(ExternalJobVersion)
                .join(ExternalJob, ExternalJob.id == ExternalJobVersion.external_job_id)
                .where(ExternalJob.external_source_id == source_id)
                .order_by(ExternalJobVersion.created_at)
            )
            return list(rows.all())

    async def jobs(self, source_id: uuid.UUID) -> list[ExternalJob]:
        async with self.sessions() as db:
            rows = await db.scalars(
                select(ExternalJob).where(ExternalJob.external_source_id == source_id)
            )
            return list(rows.all())

    async def purge(self) -> None:
        async with self.sessions() as db:
            sources = select(ExternalSource.id).where(
                ExternalSource.external_company_id.in_(self.company_ids)
            )
            jobs = select(ExternalJob.id).where(
                ExternalJob.external_company_id.in_(self.company_ids)
            )
            versions = select(ExternalJobVersion.id).where(
                ExternalJobVersion.external_job_id.in_(jobs)
            )
            runs = select(SourceRun.ingestion_run_id).where(
                SourceRun.external_source_id.in_(sources)
            )
            run_ids = list((await db.scalars(runs)).all())
            for table in _GUARDED:
                await db.execute(text(f'ALTER TABLE "{table}" DISABLE TRIGGER USER'))
            await db.execute(
                delete(DuplicateFlag).where(DuplicateFlag.external_job_version_id.in_(versions))
            )
            await db.execute(
                delete(ExternalJobReviewHistory).where(
                    ExternalJobReviewHistory.external_job_version_id.in_(versions)
                )
            )
            await db.execute(
                delete(ExternalJobPresenceHistory).where(
                    ExternalJobPresenceHistory.external_job_id.in_(jobs)
                )
            )
            await db.execute(
                delete(ExternalJobVersion).where(ExternalJobVersion.external_job_id.in_(jobs))
            )
            await db.execute(
                delete(ExternalJob).where(ExternalJob.external_company_id.in_(self.company_ids))
            )
            await db.execute(delete(SourceRun).where(SourceRun.external_source_id.in_(sources)))
            await db.execute(
                delete(ExternalSourceAudit).where(
                    ExternalSourceAudit.external_source_id.in_(sources)
                )
            )
            await db.execute(
                delete(SourceApproval).where(SourceApproval.external_source_id.in_(sources))
            )
            await db.execute(
                delete(ExternalSource).where(
                    ExternalSource.external_company_id.in_(self.company_ids)
                )
            )
            await db.execute(
                delete(ExternalCompany).where(ExternalCompany.id.in_(self.company_ids))
            )
            await db.execute(delete(IngestionRun).where(IngestionRun.id.in_(run_ids)))
            await db.execute(
                delete(IngestionRun).where(
                    ~IngestionRun.id.in_(select(SourceRun.ingestion_run_id)),
                    ~IngestionRun.id.in_(select(ExternalJobVersion.ingestion_run_id)),
                    IngestionRun.started_at >= datetime(2026, 12, 1, tzinfo=UTC),
                    IngestionRun.started_at < datetime(2026, 12, 3, tzinfo=UTC),
                )
            )
            for table in _GUARDED:
                await db.execute(text(f'ALTER TABLE "{table}" ENABLE TRIGGER USER'))
            await db.commit()


@pytest.fixture
async def harness() -> AsyncIterator[Harness]:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    h = Harness(async_sessionmaker(engine, expire_on_commit=False))
    try:
        yield h
    finally:
        await h.purge()
        await engine.dispose()


async def test_second_run_over_unchanged_fixture_data_adds_nothing(harness: Harness) -> None:
    service = harness.build(adapter=FixtureAdapter(BUNDLED_FIXTURES_DIR))
    source = await harness.source("acme-sample")
    first = await harness.run(source, service)
    runs = await harness.source_runs(first.run_id)
    assert runs[source].outcome is SourceRunOutcome.SUCCEEDED
    assert (first.jobs_fetched, first.jobs_new, runs[source].malformed) == (4, 4, 1)
    assert first.jobs_pending_review == 4
    versions = await harness.versions(source)
    assert {v.normalization_status for v in versions} == {NormalizationStatus.NORMALIZED}
    assert {v.review_status for v in versions} == {ReviewStatus.PENDING_REVIEW}

    calls = len(harness.normalization.calls)
    second = await harness.run(source, service)
    assert (second.jobs_new, second.jobs_changed, second.jobs_unchanged) == (0, 0, 4)
    assert second.jobs_pending_review == 0
    assert len(await harness.versions(source)) == 4
    assert len(harness.normalization.calls) == calls  # no Normalization call (9.5)
    assert second.outcome == IngestionRunOutcome.SUCCEEDED


async def test_one_failing_source_leaves_the_others_committed(harness: Harness) -> None:
    good = await harness.source()
    bad = await harness.source()
    broken_db = await harness.source()
    harness.adapter.answers[await harness.identifier(good)] = [esj("1"), esj("2")]
    harness.adapter.answers[await harness.identifier(bad)] = FetchFailed()
    # A value longer than its column: the insert fails inside that Source's transaction.
    harness.adapter.answers[await harness.identifier(broken_db)] = [
        esj("ok"),
        esj("x", url="https://jobs.example.com/" + "a" * 3000),
    ]
    result = await harness.run()
    runs = await harness.source_runs(result.run_id)
    assert runs[good].outcome is SourceRunOutcome.SUCCEEDED and runs[good].new == 2
    assert (runs[bad].outcome, runs[bad].error_category) == (SourceRunOutcome.FAILED, "failed")
    assert (runs[broken_db].outcome, runs[broken_db].error_category) == (
        SourceRunOutcome.FAILED,
        "database_error",
    )
    assert await harness.jobs(broken_db) == []  # its whole transaction rolled back
    assert len(await harness.jobs(good)) == 2
    assert result.outcome == IngestionRunOutcome.PARTIAL
    assert (result.sources_read, result.sources_failed) == (1, 2)
    for run in runs.values():
        assert run.error_message is None or "example.com" not in run.error_message


async def test_malformed_response_touches_no_external_job(harness: Harness) -> None:
    source = await harness.source()
    ident = await harness.identifier(source)
    harness.adapter.answers[ident] = [esj("1")]
    await harness.run(source)
    harness.adapter.answers[ident] = MalformedResponse("x")
    result = await harness.run(source)
    runs = await harness.source_runs(result.run_id)
    assert runs[source].outcome is SourceRunOutcome.MALFORMED_RESPONSE
    jobs = await harness.jobs(source)
    assert [j.presence for j in jobs] == [Presence.LISTED] and jobs[0].missing_streak == 0
    assert result.outcome == IngestionRunOutcome.FAILED


async def test_provider_calls_are_retried_at_most_twice(harness: Harness) -> None:
    attempts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(str(request.url))
        return httpx.Response(503)

    async def no_sleep(_: float) -> None:
        return None

    async def public(_: str) -> list[Any]:
        import ipaddress

        return [ipaddress.ip_address("93.184.216.34")]

    def factory(limits: FetchLimits, agent: str, lock: HostLock) -> SafeFetcher:
        return HttpSafeFetcher(
            limits,
            agent,
            host_lock=lock,
            resolver=public,
            transport=httpx.MockTransport(handler),
            sleep=no_sleep,
        )

    async def read(fetcher: SafeFetcher) -> FetchResult:
        await fetcher.get("https://boards-api.example.com/v1/boards/acme/jobs")
        return FetchResult([], [])

    source = await harness.source()
    harness.adapter.answers[await harness.identifier(source)] = read
    result = await harness.run(source, harness.build(fetcher_factory=factory))
    runs = await harness.source_runs(result.run_id)
    assert runs[source].outcome is SourceRunOutcome.FAILED
    assert len(attempts) == 3  # the first try and two retries (7.5)


async def test_normalization_failure_and_the_three_attempt_limit(harness: Harness) -> None:
    source = await harness.source()
    harness.adapter.answers[await harness.identifier(source)] = [esj("1")]
    harness.normalization.unavailable = True
    result = await harness.run(source)
    runs = await harness.source_runs(result.run_id)
    assert runs[source].outcome is SourceRunOutcome.SUCCEEDED
    [version] = await harness.versions(source)
    assert (version.normalization_status, version.normalization_attempts) == (
        NormalizationStatus.FAILED,
        1,
    )
    await harness.run(source)
    await harness.run(source)
    [version] = await harness.versions(source)
    assert version.normalization_attempts == 3
    calls = len(harness.normalization.calls)
    await harness.run(source)  # no attempts left: asks for a manual retry instead
    assert len(harness.normalization.calls) == calls
    harness.normalization.unavailable = False
    [version] = await harness.versions(source)
    assert version.normalization_status is NormalizationStatus.FAILED


async def test_retry_recovers_a_failed_version_at_the_next_run(harness: Harness) -> None:
    source = await harness.source()
    harness.adapter.answers[await harness.identifier(source)] = [esj("1")]
    harness.normalization.invalid = True
    await harness.run(source)
    harness.normalization.invalid = False
    await harness.run(source)
    [version] = await harness.versions(source)
    assert version.normalization_status is NormalizationStatus.NORMALIZED
    assert version.review_status is ReviewStatus.PENDING_REVIEW


async def test_no_ai_service_leaves_versions_pending_and_the_run_successful(
    harness: Harness,
) -> None:
    source = await harness.source()
    harness.adapter.answers[await harness.identifier(source)] = [esj("1"), esj("2")]
    result = await harness.run(
        source, harness.build(normalization=UnavailableNormalizationClient())
    )
    runs = await harness.source_runs(result.run_id)
    assert runs[source].outcome is SourceRunOutcome.SUCCEEDED
    assert result.jobs_pending_review == 0
    versions = await harness.versions(source)
    assert {(v.normalization_status, v.normalization_attempts) for v in versions} == {
        (NormalizationStatus.PENDING, 0)
    }


async def test_suspicious_read_leaves_presence_unchanged(harness: Harness) -> None:
    source = await harness.source()
    ident = await harness.identifier(source)
    harness.adapter.answers[ident] = [esj(str(i)) for i in range(4)]
    await harness.run(source)
    harness.adapter.answers[ident] = [esj("0")]  # 1 of 4: under half
    result = await harness.run(source)
    runs = await harness.source_runs(result.run_id)
    assert (runs[source].outcome, runs[source].error_category) == (
        SourceRunOutcome.SUSPICIOUS,
        "suspicious",
    )
    assert {j.presence for j in await harness.jobs(source)} == {Presence.LISTED}
    harness.adapter.answers[ident] = []
    result = await harness.run(source)
    assert (await harness.source_runs(result.run_id))[source].outcome is SourceRunOutcome.SUSPICIOUS
    assert result.outcome == IngestionRunOutcome.SUCCEEDED


async def test_absent_jobs_go_missing_then_expired(harness: Harness) -> None:
    source = await harness.source()
    ident = await harness.identifier(source)
    harness.adapter.answers[ident] = [esj("1"), esj("2")]
    await harness.run(source)
    harness.adapter.answers[ident] = [esj("1")]  # half: not under the ratio
    first = await harness.run(source)
    second = await harness.run(source)
    assert (first.jobs_missing, second.jobs_expired) == (1, 1)


async def test_skipped_and_disabled_sources(harness: Harness) -> None:
    disabled = await harness.source(enabled=False)
    async with harness.sessions() as db:
        unapproved = ExternalSource(
            id=uuid.uuid4(),
            external_company_id=harness.company_ids[0],
            provider=Provider.GREENHOUSE,
            source_identifier=f"gh-{uuid.uuid4().hex[:10]}",
            enabled=True,
            min_interval_hours=0,
            created_at=harness.clock(),
            updated_at=harness.clock(),
        )
        db.add(unapproved)
        await db.commit()
    result = await harness.run()
    runs = await harness.source_runs(result.run_id)
    assert disabled not in runs
    assert (runs[unapproved.id].outcome, result.sources_skipped) == (
        SourceRunOutcome.SKIPPED_NOT_APPROVED,
        1,
    )


async def test_duplicate_flag_across_sources(harness: Harness) -> None:
    a = await harness.source()
    b = await harness.source()
    async with harness.sessions() as db:  # same company for both Sources
        source_b = await db.get(ExternalSource, b)
        assert source_b is not None
        source_b.external_company_id = harness.company_ids[0]
        await db.commit()
    harness.adapter.answers[await harness.identifier(a)] = [
        esj("1", url="https://x.example.com/j/1")
    ]
    harness.adapter.answers[await harness.identifier(b)] = [
        esj("9", url="https://x.example.com/j/1")
    ]
    await harness.run()
    versions = await harness.versions(b) + await harness.versions(a)
    async with harness.sessions() as db:
        flags = (
            await db.scalars(
                select(DuplicateFlag).where(
                    DuplicateFlag.external_job_version_id.in_([v.id for v in versions])
                )
            )
        ).all()
    assert flags and all(f.strength == "strong" for f in flags)


async def test_summary_line_names_the_run_and_every_count(harness: Harness) -> None:
    source = await harness.source()
    harness.adapter.answers[await harness.identifier(source)] = [esj("1")]
    result = await harness.run(source)
    line = result.summary_line()
    assert "\n" not in line and str(result.run_id) in line
    for word in (
        "sources_read=1",
        "sources_failed=0",
        "sources_skipped=0",
        "fetched=1",
        "new=1",
        "changed=0",
        "unchanged=0",
        "pending_review=1",
        "missing=0",
        "expired=0",
    ):
        assert word in line


@asynccontextmanager
async def _lock_held_elsewhere() -> AsyncIterator[None]:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.connect() as connection:
            await connection.execute(
                text("select pg_try_advisory_lock(:k)"), {"k": EXTERNAL_JOB_INGESTION_LOCK_KEY}
            )
            try:
                yield
            finally:
                await connection.execute(
                    text("select pg_advisory_unlock(:k)"), {"k": EXTERNAL_JOB_INGESTION_LOCK_KEY}
                )
    finally:
        await engine.dispose()


async def test_an_overlapping_run_does_nothing(harness: Harness) -> None:
    async with _lock_held_elsewhere():
        assert (
            await run_ingestion_locked(
                harness.sessions, harness.service, trigger=IngestionTrigger.SCHEDULED, actor_id=None
            )
            is None
        )
    assert harness.adapter.calls == []


class _Closable:
    async def aclose(self) -> None:
        return None


def _fake_app(service: Any) -> SimpleNamespace:
    return SimpleNamespace(
        state=SimpleNamespace(
            ingestion_service=service,
            identity_client=_Closable(),
            candidate_client=_Closable(),
            referral_count_source=object(),
            job_application_count_source=object(),
            normalization_client=_Closable(),
        )
    )


class _FakeService:
    def __init__(self) -> None:
        self.calls: list[uuid.UUID | None] = []

    async def run_external_job_ingestion(
        self,
        *,
        trigger: IngestionTrigger,
        actor_id: uuid.UUID | None,
        source_id: uuid.UUID | None = None,
        run_id: uuid.UUID | None = None,
    ) -> Any:
        self.calls.append(source_id)
        from app.services.ingestion import IngestionRunResult

        return IngestionRunResult(uuid.UUID(int=5), "succeeded", 1, 0, 0, 2, 2, 0, 0, 2, 0, 0)


async def test_the_command_runs_once_and_prints_one_line(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    service = _FakeService()
    monkeypatch.setattr("app.main.create_app", lambda: _fake_app(service))
    source = uuid.uuid4()
    code = await asyncio.to_thread(
        cli.main, ["run-external-job-ingestion", "--source-id", str(source)]
    )
    assert code == 0 and service.calls == [source]
    out = capsys.readouterr().out.strip().splitlines()
    assert len(out) == 1 and out[0].startswith(
        "external-job-ingestion: run_id=00000000-0000-0000-0000-000000000005"
    )


async def test_the_command_exits_3_naming_the_lock(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    service = _FakeService()
    monkeypatch.setattr("app.main.create_app", lambda: _fake_app(service))
    async with _lock_held_elsewhere():
        code = await asyncio.to_thread(cli.main, ["run-external-job-ingestion"])
    assert code == 3 and service.calls == []
    assert "external job ingestion lock" in capsys.readouterr().err


def test_the_command_rejects_a_bad_source_id(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["run-external-job-ingestion", "--source-id", "nope"]) == 2


async def test_counts_are_consistent(harness: Harness) -> None:
    source = await harness.source()
    harness.adapter.answers[await harness.identifier(source)] = [esj("1")]
    result = await harness.run(source)
    async with harness.sessions() as db:
        total = await db.scalar(
            select(func.count())
            .select_from(SourceRun)
            .where(SourceRun.ingestion_run_id == result.run_id)
        )
        run = await db.get(IngestionRun, result.run_id)
    assert total == 1 and run is not None and run.ended_at is not None
