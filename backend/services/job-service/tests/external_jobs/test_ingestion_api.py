"""Ingestion_Runs and the manual trigger over HTTP (external-job-feed 15.2; Requirements
6.2-6.5, 7.9, 27.4)."""

import asyncio
import os
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.deps import get_manual_ingestion_trigger
from app.models.enums import IngestionRunOutcome, IngestionTrigger, SourceRunOutcome
from app.models.ingestion_run import IngestionRun
from app.models.source_run import SourceRun
from app.services.ingestion import IngestionRunResult
from app.services.ingestion_admin import ManualIngestionTrigger
from app.services.ingestion_runs import ERROR_MESSAGES
from tests.conftest import requires_db
from tests.external_jobs.api_harness import ApiHarness
from tests.external_jobs.builders import NOW, company_source_run

pytestmark = [pytest.mark.integration, requires_db]

BASE = "/admin/external-jobs/ingestion-runs"
Committed = tuple[async_sessionmaker[AsyncSession], "BlockingIngestion"]


class BlockingIngestion:
    """Stores the run like the real service, then waits until released."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self.sessions = sessions
        self.release = asyncio.Event()
        self.started: list[uuid.UUID | None] = []
        self.run_ids: list[uuid.UUID] = []

    async def create_run(
        self, *, trigger: IngestionTrigger, actor_id: uuid.UUID | None
    ) -> uuid.UUID:
        async with self.sessions() as db:
            run = IngestionRun(
                id=uuid.uuid4(), trigger=trigger, started_by=actor_id, started_at=NOW
            )
            db.add(run)
            await db.commit()
            self.run_ids.append(run.id)
            return run.id

    async def run_external_job_ingestion(
        self,
        *,
        trigger: IngestionTrigger,
        actor_id: uuid.UUID | None,
        source_id: uuid.UUID | None = None,
        run_id: uuid.UUID | None = None,
    ) -> IngestionRunResult:
        self.started.append(source_id)
        await self.release.wait()
        async with self.sessions() as db:
            run = await db.get(IngestionRun, run_id)
            assert run is not None
            run.ended_at = NOW + timedelta(minutes=1)
            run.outcome = IngestionRunOutcome.SUCCEEDED
            await db.commit()
        assert run_id is not None
        return IngestionRunResult(run_id, "succeeded", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)


@pytest.fixture
async def committed() -> AsyncIterator[tuple[async_sessionmaker[AsyncSession], BlockingIngestion]]:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    ingestion = BlockingIngestion(sessions)
    try:
        yield sessions, ingestion
    finally:
        ingestion.release.set()
        await asyncio.sleep(0.05)
        async with sessions() as db:
            await db.execute(delete(IngestionRun).where(IngestionRun.id.in_(ingestion.run_ids)))
            await db.commit()
        await engine.dispose()


def use_trigger(
    api: ApiHarness,
    sessions: async_sessionmaker[AsyncSession],
    ingestion: BlockingIngestion,
    *,
    enabled: bool,
    tasks: set[asyncio.Task[None]],
) -> None:
    api.app.dependency_overrides[get_manual_ingestion_trigger] = lambda: ManualIngestionTrigger(
        enabled=enabled,
        sessions=sessions,
        ingestion=ingestion,
        tasks=tasks,
    )


async def test_trigger_is_not_found_when_disabled(api: ApiHarness, committed: Committed) -> None:
    sessions, ingestion = committed
    use_trigger(api, sessions, ingestion, enabled=False, tasks=set())
    response = await api.client.post(BASE, json={})
    assert response.status_code == 404
    assert ingestion.run_ids == []


async def test_accepted_trigger_answers_at_once_and_a_second_is_a_conflict(
    api: ApiHarness, committed: Committed
) -> None:
    sessions, ingestion = committed
    tasks: set[asyncio.Task[None]] = set()
    use_trigger(api, sessions, ingestion, enabled=True, tasks=tasks)
    first = await asyncio.wait_for(api.client.post(BASE, json={}), timeout=5)
    assert first.status_code == 202
    run_id = first.json()["run_id"]
    assert run_id == str(ingestion.run_ids[0])
    await asyncio.sleep(0.05)
    assert ingestion.started == [None]  # running in the background, not finished
    second = await api.client.post(BASE, json={})
    assert second.status_code == 409
    error = second.json()["error"]
    assert error["code"] == "ingestion_in_progress" and error["current_status"] == run_id
    ingestion.release.set()
    await asyncio.gather(*tasks)
    third = await api.client.post(BASE, json={})
    assert third.status_code == 202  # the lock was released when the run ended
    ingestion.release.set()
    await asyncio.gather(*tasks)


async def test_trigger_for_an_unknown_source_is_not_found(
    api: ApiHarness, committed: Committed
) -> None:
    sessions, ingestion = committed
    use_trigger(api, sessions, ingestion, enabled=True, tasks=set())
    response = await api.client.post(BASE, json={"source_id": str(uuid.uuid4())})
    assert response.status_code == 404


async def test_runs_newest_first_with_source_run_errors(api: ApiHarness) -> None:
    company, source, run = await company_source_run(api.db)
    older = IngestionRun(
        id=uuid.uuid4(),
        trigger=IngestionTrigger.SCHEDULED,
        started_at=NOW - timedelta(days=1),
        ended_at=NOW - timedelta(days=1),
        outcome=IngestionRunOutcome.FAILED,
    )
    api.db.add(older)
    run.ended_at = NOW
    run.outcome = IngestionRunOutcome.SUCCEEDED
    api.db.add_all(
        [
            SourceRun(
                id=uuid.uuid4(),
                ingestion_run_id=run.id,
                external_source_id=source.id,
                outcome=SourceRunOutcome.SUSPICIOUS,
                started_at=NOW,
                ended_at=NOW,
                fetched=1,
                error_category="suspicious",
                error_message=ERROR_MESSAGES["suspicious"],
            ),
            SourceRun(
                id=uuid.uuid4(),
                ingestion_run_id=older.id,
                external_source_id=source.id,
                outcome=SourceRunOutcome.FAILED,
                started_at=older.started_at,
                ended_at=older.started_at,
                error_category="failed",
                error_message="The provider could not be read.",
            ),
        ]
    )
    await api.db.commit()
    runs = (await api.client.get(BASE)).json()
    ids = [r["id"] for r in runs]
    assert ids.index(str(run.id)) < ids.index(str(older.id))
    detail = (await api.client.get(f"{BASE}/{older.id}")).json()
    [source_run] = detail["source_runs"]
    assert (source_run["outcome"], source_run["error_category"]) == ("failed", "failed")
    assert source_run["error_message"] == "The provider could not be read."
    assert source_run["external_company"] == company.display_name
    suspicious = (await api.client.get(f"{BASE}/{run.id}")).json()["source_runs"][0]
    assert suspicious["outcome"] == "suspicious" and suspicious["counts"]["fetched"] == 1
    assert (await api.client.get(f"{BASE}/{uuid.uuid4()}")).status_code == 404


async def test_trigger_state(api: ApiHarness) -> None:
    body = (await api.client.get(f"{BASE}/trigger")).json()
    assert set(body) == {"enabled", "active_run_id"}
    assert isinstance(body["enabled"], bool)
