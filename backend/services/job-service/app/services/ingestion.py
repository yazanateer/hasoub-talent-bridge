"""One Ingestion_Run (external-job-feed Requirements 4.1, 5, 7, 9.5, 9.6, 10.1, 10.10-10.12,
22.7, NFR 2, NFR 4.1).

``IngestionService.run_external_job_ingestion`` is the one function every trigger
calls (the CLI, the manual admin trigger and, later, a scheduler):

1. retry every ``Pending`` or ``Failed`` version with attempts left (10.11);
2. for each due Source, in its own transaction (NFR 2.3): check the Source,
   read it through its Adapter and the ``SafeFetcher``, upsert jobs and versions,
   and apply Presence unless the read failed or was ``suspicious`` (7.10, 7.11);
   a failure rolls back only that Source and the run goes on (7.4, 7.7);
3. after the Source's commit, normalize its new versions with bounded
   concurrency (10.1); a failure sets ``Failed`` and never fails the Source_Run;
   a normalized version gets its review state and, as a Review_Item, its
   Duplicate_Flags;
4. sweep retained source content, end the run and log one summary line.

A version whose Normalization_Status is ``Pending`` or ``Failed`` is never a
Review_Item: the queue reads only ``Normalized`` versions (10.12). Logs carry
identifiers, counts, outcomes and durations only (21.5).
"""

import asyncio
import logging
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.adapters.base import (
    ExternalJobSourceAdapter,
    FetchResult,
    MalformedResponse,
    ProviderNotAvailable,
    SourceConfig,
    get_adapter,
)
from app.clients.ai_matching import (
    AiMatchingNormalizationClient,
    NormalizationInvalidResponseError,
    NormalizationNotConfiguredError,
    NormalizationUnavailableError,
)
from app.clients.safe_fetch import (
    AccessDenied,
    FetchError,
    FetchLimits,
    HostLock,
    HttpSafeFetcher,
    RateLimited,
    SafeFetcher,
    UrlBlocked,
)
from app.core.clock import Clock
from app.core.external_job_settings import ExternalJobSettings
from app.models.enums import (
    IngestionTrigger,
    NormalizationStatus,
    Presence,
    Provider,
    SourceRunOutcome,
)
from app.models.external_company import ExternalCompany
from app.models.external_job import ExternalJob
from app.models.external_job_version import ExternalJobVersion
from app.models.ingestion_run import IngestionRun
from app.services.content_retention import sweep_source_content
from app.services.duplicate_detection import (
    DuplicateRecord,
    Thresholds,
    find_duplicates,
    flag_rows,
)
from app.services.external_source_rules import provider_error, source_identifier_error
from app.services.identity_dedupe import UpsertOutcome, upsert_external_job
from app.services.ingestion_runs import (
    SKIPPED,
    SUCCEEDED,
    DueSource,
    SourceRunCounts,
    SourceRunRecord,
    due_sources,
    run_outcome,
    source_run_row,
    start_run,
)
from app.services.material_change import assign_review_state
from app.services.presence import apply_successful_read
from app.services.run_lock import EXTERNAL_JOB_INGESTION_LOCK_KEY, run_locked

logger = logging.getLogger(__name__)

FetcherFactory = Callable[[FetchLimits, str, HostLock], SafeFetcher]


@dataclass(frozen=True)
class IngestionRunResult:
    run_id: uuid.UUID
    outcome: str
    sources_read: int
    sources_failed: int
    sources_skipped: int
    jobs_fetched: int
    jobs_new: int
    jobs_changed: int
    jobs_unchanged: int
    jobs_pending_review: int
    jobs_missing: int
    jobs_expired: int
    duration_ms: int = 0

    def summary_line(self) -> str:
        """One line with the run id and the counts (5.6); identifiers and counts only."""
        return (
            f"external-job-ingestion: run_id={self.run_id} outcome={self.outcome} "
            f"sources_read={self.sources_read} sources_failed={self.sources_failed} "
            f"sources_skipped={self.sources_skipped} fetched={self.jobs_fetched} "
            f"new={self.jobs_new} changed={self.jobs_changed} "
            f"unchanged={self.jobs_unchanged} pending_review={self.jobs_pending_review} "
            f"missing={self.jobs_missing} expired={self.jobs_expired} "
            f"duration_ms={self.duration_ms}"
        )


@dataclass
class _SourceWork:
    record: SourceRunRecord
    new_version_ids: list[uuid.UUID] = field(default_factory=list)


def _default_fetcher(limits: FetchLimits, user_agent: str, host_lock: HostLock) -> SafeFetcher:
    return HttpSafeFetcher(limits, user_agent, host_lock=host_lock)


def _outcome_of(error: FetchError) -> SourceRunOutcome:
    if isinstance(error, UrlBlocked):
        return SourceRunOutcome.BLOCKED_URL
    if isinstance(error, RateLimited):
        return SourceRunOutcome.RATE_LIMITED
    if isinstance(error, AccessDenied):
        return SourceRunOutcome.ACCESS_DENIED
    return SourceRunOutcome.FAILED


class IngestionService:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        clock: Clock,
        settings: ExternalJobSettings,
        normalization: AiMatchingNormalizationClient,
        adapters: Mapping[Provider, ExternalJobSourceAdapter],
        *,
        app_env: str,
        fetcher_factory: FetcherFactory = _default_fetcher,
    ) -> None:
        self._sessions = sessions
        self._clock = clock
        self._settings = settings
        self._normalization = normalization
        self._adapters = adapters
        self._app_env = app_env
        self._fetcher_factory = fetcher_factory
        self._host_lock = HostLock()
        self._limits = FetchLimits(
            timeout_seconds=settings.external_job_fetch_timeout_seconds,
            max_response_bytes=settings.external_job_max_response_bytes,
            max_requests_per_source=settings.external_job_max_requests_per_source,
            max_jobs_per_source=settings.external_job_max_jobs_per_source,
            max_redirects=settings.external_job_max_redirects,
            rate_limit_budget_seconds=settings.external_job_rate_limit_budget_seconds,
        )
        self._semaphore = asyncio.Semaphore(settings.external_job_normalization_concurrency)

    async def create_run(
        self, *, trigger: IngestionTrigger, actor_id: uuid.UUID | None
    ) -> uuid.UUID:
        """Store a new Ingestion_Run and return its id (7.1); the manual trigger calls
        this first so it can answer with the id at once (6.4)."""
        async with self._sessions() as db:
            run = start_run(trigger=trigger, actor_id=actor_id, now=self._clock())
            db.add(run)
            await db.commit()
            return run.id

    async def run_external_job_ingestion(
        self,
        *,
        trigger: IngestionTrigger,
        actor_id: uuid.UUID | None,
        source_id: uuid.UUID | None = None,
        run_id: uuid.UUID | None = None,
    ) -> IngestionRunResult:
        """One Ingestion_Run, restricted to ``source_id`` when given (6.1). ``run_id``
        names a run already stored by ``create_run``."""
        started = time.monotonic()
        if run_id is None:
            run_id = await self.create_run(trigger=trigger, actor_id=actor_id)
        await self._retry_pending()
        async with self._sessions() as db:
            sources = await due_sources(
                db,
                now=self._clock(),
                min_interval_hours=self._settings.external_job_min_interval_hours,
                app_env=self._app_env,
                source_id=source_id,
            )
        records: list[SourceRunRecord] = []
        for source in sources:
            records.append(await self._run_source(run_id, source))
        await self._sweep_retention()
        outcome = run_outcome(r.outcome for r in records)
        async with self._sessions() as db:
            run = await db.get(IngestionRun, run_id)
            assert run is not None
            run.ended_at = self._clock()
            run.outcome = outcome
            await db.commit()
        result = self._result(run_id, outcome.value, records, started)
        logger.info("%s", result.summary_line())
        return result

    def _result(
        self,
        run_id: uuid.UUID,
        outcome: str,
        records: Sequence[SourceRunRecord],
        started: float,
    ) -> IngestionRunResult:
        def total(name: str) -> int:
            return sum(getattr(r.counts, name) for r in records)

        return IngestionRunResult(
            run_id=run_id,
            outcome=outcome,
            sources_read=sum(1 for r in records if r.outcome in SUCCEEDED),
            sources_failed=sum(
                1 for r in records if r.outcome not in SUCCEEDED and r.outcome not in SKIPPED
            ),
            sources_skipped=sum(1 for r in records if r.outcome in SKIPPED),
            jobs_fetched=total("fetched"),
            jobs_new=total("new"),
            jobs_changed=total("changed"),
            jobs_unchanged=total("unchanged"),
            jobs_pending_review=total("pending_review"),
            jobs_missing=total("missing"),
            jobs_expired=total("expired"),
            duration_ms=int((time.monotonic() - started) * 1000),
        )

    # -- one Source -----------------------------------------------------------

    async def _run_source(self, run_id: uuid.UUID, source: DueSource) -> SourceRunRecord:
        started_at = self._clock()
        try:
            work = await self._read_and_store(run_id, source, started_at)
        except Exception:
            logger.exception("external job source %s failed", source.source_id)
            work = _SourceWork(
                SourceRunRecord(
                    source.source_id,
                    SourceRunOutcome.FAILED,
                    started_at,
                    started_at,
                    error_category="internal_error",
                )
            )
        if work.new_version_ids:
            work.record.counts.pending_review = await self._normalize_all(work.new_version_ids)
        work.record.ended_at = self._clock()
        async with self._sessions() as db:
            db.add(source_run_row(run_id, work.record))
            await db.commit()
        logger.info(
            "external job source %s run %s outcome=%s fetched=%d",
            source.source_id,
            run_id,
            work.record.outcome.value,
            work.record.counts.fetched,
        )
        return work.record

    def _ended(
        self, source: DueSource, outcome: SourceRunOutcome, started_at: datetime, category: str
    ) -> _SourceWork:
        return _SourceWork(
            SourceRunRecord(
                source.source_id, outcome, started_at, self._clock(), error_category=category
            )
        )

    async def _read_and_store(
        self, run_id: uuid.UUID, source: DueSource, started_at: datetime
    ) -> _SourceWork:
        if not source.approved:
            return self._ended(
                source, SourceRunOutcome.SKIPPED_NOT_APPROVED, started_at, "not_approved"
            )
        if provider_error(source.provider, self._app_env) is not None:
            return self._ended(
                source, SourceRunOutcome.FAILED, started_at, "provider_not_available"
            )
        if source_identifier_error(source.provider, source.source_identifier) is not None:
            return self._ended(source, SourceRunOutcome.BLOCKED_URL, started_at, "blocked_url")
        try:
            adapter = get_adapter(source.provider, self._app_env, self._adapters)
            fetcher = self._fetcher_factory(
                self._limits, self._settings.external_job_user_agent, self._host_lock
            )
            fetched = await adapter.fetch_open_jobs(
                SourceConfig(
                    source.source_id,
                    source.provider,
                    source.source_identifier,
                    source.company_display_name,
                ),
                fetcher=fetcher,
            )
        except ProviderNotAvailable:
            return self._ended(
                source, SourceRunOutcome.FAILED, started_at, "provider_not_available"
            )
        except MalformedResponse:
            return self._ended(
                source, SourceRunOutcome.MALFORMED_RESPONSE, started_at, "malformed_response"
            )
        except FetchError as error:
            return self._ended(source, _outcome_of(error), started_at, error.category)
        try:
            return await self._store(run_id, source, fetched, started_at)
        except SQLAlchemyError:
            logger.warning("external job source %s: database write failed", source.source_id)
            return self._ended(source, SourceRunOutcome.FAILED, started_at, "database_error")

    async def _store(
        self, run_id: uuid.UUID, source: DueSource, fetched: FetchResult, started_at: datetime
    ) -> _SourceWork:
        settings = self._settings
        jobs = fetched.jobs[: settings.external_job_max_jobs_per_source]
        counts = SourceRunCounts(fetched=len(jobs), malformed=len(fetched.malformed))
        new_versions: list[uuid.UUID] = []
        async with self._sessions() as db:
            try:
                listed_before = (
                    await db.scalar(
                        select(func.count())
                        .select_from(ExternalJob)
                        .where(
                            ExternalJob.external_source_id == source.source_id,
                            ExternalJob.presence == Presence.LISTED,
                        )
                    )
                    or 0
                )
                now = self._clock()
                seen: list[uuid.UUID] = []
                for job in jobs:
                    result = await upsert_external_job(
                        db,
                        source_id=source.source_id,
                        company_id=source.company_id,
                        company_display_name=source.company_display_name,
                        job=job,
                        run_id=run_id,
                        now=now,
                        max_content_bytes=settings.external_job_source_content_max_bytes,
                    )
                    seen.append(result.job.id)
                    if result.outcome is UpsertOutcome.NEW:
                        counts.new += 1
                    elif result.outcome is UpsertOutcome.CHANGED:
                        counts.changed += 1
                    else:
                        counts.unchanged += 1
                    if result.outcome is not UpsertOutcome.UNCHANGED and result.version:
                        new_versions.append(result.version.id)
                suspicious = not jobs or (
                    listed_before > 0
                    and len(jobs) < settings.external_job_suspicious_ratio * listed_before
                )
                if not suspicious:
                    presence = await apply_successful_read(
                        db,
                        source_id=source.source_id,
                        seen_job_ids=seen,
                        run_id=run_id,
                        now=now,
                        missing_threshold=settings.external_job_missing_threshold,
                        open_ended_expiry_days=settings.external_job_open_ended_expiry_days,
                    )
                    counts.missing = presence.missing
                    counts.expired = presence.expired
                await db.commit()
            except Exception:
                await db.rollback()
                raise
        outcome = SourceRunOutcome.SUSPICIOUS if suspicious else SourceRunOutcome.SUCCEEDED
        record = SourceRunRecord(
            source.source_id,
            outcome,
            started_at,
            self._clock(),
            counts,
            error_category="suspicious" if suspicious else None,
        )
        return _SourceWork(record, new_versions)

    # -- Normalization --------------------------------------------------------

    async def _retry_pending(self) -> None:
        """Retry every ``Pending`` or ``Failed`` version with attempts left (10.11)."""
        async with self._sessions() as db:
            ids = (
                await db.scalars(
                    select(ExternalJobVersion.id)
                    .where(
                        ExternalJobVersion.normalization_status.in_(
                            (NormalizationStatus.PENDING, NormalizationStatus.FAILED)
                        ),
                        ExternalJobVersion.normalization_attempts
                        < self._settings.external_job_normalization_max_attempts,
                    )
                    .order_by(ExternalJobVersion.created_at, ExternalJobVersion.id)
                )
            ).all()
        if ids:
            await self._normalize_all(list(ids))

    async def _normalize_all(self, version_ids: Sequence[uuid.UUID]) -> int:
        """Normalize ``version_ids`` with bounded concurrency; returns how many became
        Review_Items."""
        results = await asyncio.gather(*(self._normalize_guarded(v) for v in version_ids))
        return sum(results)

    async def _normalize_guarded(self, version_id: uuid.UUID) -> bool:
        async with self._semaphore:
            try:
                return await self.normalize_version(version_id)
            except Exception:
                logger.exception("external job version %s: normalization step failed", version_id)
                return False

    async def normalize_version(self, version_id: uuid.UUID) -> bool:
        """Normalize one version; True when it became a Review_Item. The model call
        runs outside any transaction; the result is written under a row lock."""
        async with self._sessions() as db:
            version = await db.get(ExternalJobVersion, version_id)
            if version is None or version.normalization_status is NormalizationStatus.NORMALIZED:
                return False
            title, location_text = version.title, version.location_text
            source_content = version.source_content or ""
        started = time.monotonic()
        try:
            normalized = await self._normalization.normalize(
                external_job_version_id=version_id,
                title=title,
                location_text=location_text,
                source_content=source_content,
                language_hint=None,
            )
        except NormalizationNotConfiguredError:
            return False  # no AI service: stays Pending, no attempt used
        except (NormalizationUnavailableError, NormalizationInvalidResponseError) as error:
            await self._mark_failed(version_id)
            logger.info(
                "external job version %s normalization failed (%s) in %d ms",
                version_id,
                type(error).__name__,
                int((time.monotonic() - started) * 1000),
            )
            return False
        async with self._sessions() as db:
            version = await db.scalar(
                select(ExternalJobVersion)
                .where(ExternalJobVersion.id == version_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            if version is None or version.normalization_status is NormalizationStatus.NORMALIZED:
                await db.rollback()
                return False
            version.normalized_job = normalized.model_dump(mode="json")
            version.normalization_status = NormalizationStatus.NORMALIZED
            version.normalization_attempts += 1
            now = self._clock()
            assignment = await assign_review_state(db, version, now=now)
            if assignment.is_review_item:
                await self._flag_duplicates(db, version, now)
            await db.commit()
        logger.info(
            "external job version %s normalized in %d ms",
            version_id,
            int((time.monotonic() - started) * 1000),
        )
        return assignment.is_review_item

    async def _mark_failed(self, version_id: uuid.UUID) -> None:
        async with self._sessions() as db:
            version = await db.scalar(
                select(ExternalJobVersion)
                .where(ExternalJobVersion.id == version_id)
                .with_for_update()
            )
            if version is not None and version.normalization_status is not (
                NormalizationStatus.NORMALIZED
            ):
                version.normalization_status = NormalizationStatus.FAILED
                version.normalization_attempts += 1
            await db.commit()

    async def _flag_duplicates(
        self, db: AsyncSession, version: ExternalJobVersion, now: datetime
    ) -> None:
        row = (
            await db.execute(
                select(ExternalJob, ExternalCompany.display_name)
                .join(ExternalCompany, ExternalCompany.id == ExternalJob.external_company_id)
                .where(ExternalJob.id == version.external_job_id)
            )
        ).one()
        job, company_name = row
        normalized = version.normalized_job or {}

        def value(name: str) -> str | None:
            found = (normalized.get(name) or {}).get("value")
            return found if isinstance(found, str) else None

        matches = await find_duplicates(
            db,
            company_id=job.external_company_id,
            company_display_name=company_name,
            source_id=job.external_source_id,
            record=DuplicateRecord(
                value("title") or version.title,
                value("location") or version.location_text,
                version.canonical_source_url,
                version.apply_url,
            ),
            description=value("description") or version.source_content or "",
            exclude_external_job_id=job.id,
            thresholds=Thresholds(
                strong=self._settings.external_job_duplicate_strong_threshold,
                possible=self._settings.external_job_duplicate_possible_threshold,
            ),
        )
        db.add_all(flag_rows(version.id, matches, now))

    async def _sweep_retention(self) -> None:
        try:
            async with self._sessions() as db:
                cleared = await sweep_source_content(
                    db,
                    now=self._clock(),
                    retention_days=self._settings.external_job_content_retention_days,
                )
                await db.commit()
            if cleared:
                logger.info("external job content retention cleared %d version(s)", cleared)
        except SQLAlchemyError:
            logger.warning("external job content retention sweep failed")


async def run_ingestion_locked(
    sessions: async_sessionmaker[AsyncSession],
    service: IngestionService,
    *,
    trigger: IngestionTrigger,
    actor_id: uuid.UUID | None,
    source_id: uuid.UUID | None = None,
    run_id: uuid.UUID | None = None,
) -> IngestionRunResult | None:
    """``run_external_job_ingestion`` under EXTERNAL_JOB_INGESTION_LOCK_KEY; ``None``
    when another run holds the lock, and then nothing was done (5.3)."""

    async def work() -> IngestionRunResult:
        return await service.run_external_job_ingestion(
            trigger=trigger, actor_id=actor_id, source_id=source_id, run_id=run_id
        )

    return await run_locked(sessions, EXTERNAL_JOB_INGESTION_LOCK_KEY, work)
