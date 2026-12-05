"""The whole feed through the real routers and services (external-job-feed 23.1;
Requirements 9.7, 13.1, 14.5, 16.1, 19.1, 19.5, 22.5, 26.1, 27.6).

Committed rows (every Source commits on its own), a ``fixture`` Source read from a
temporary fixtures directory, and the fake Normalization client built from the
contract examples. Everything the test makes is removed afterwards.
"""

import json
import os
import shutil
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.adapters.fixture import BUNDLED_FIXTURES_DIR, FixtureAdapter
from app.api.deps import get_clock, get_current_session
from app.core.config import get_settings
from app.db.session import get_session
from app.main import create_app
from app.models.enums import IngestionTrigger, JobReason, JobStatus, Provider
from app.models.job import Job
from app.services.demo_purge import SPEC, load_metadata, purge
from app.services.ingestion import IngestionService
from tests.conftest import requires_db
from tests.external_jobs.api_harness import ADMIN
from tests.external_jobs.test_ingestion import SETTINGS, Clock, Harness
from tests.fakes import FakeNormalizationClient, field, response_for

pytestmark = [pytest.mark.integration, requires_db]

C = "/admin/external-jobs/companies"
Q = "/admin/external-jobs/review-queue"


class Pipeline:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        fixtures: Path,
        client: httpx.AsyncClient,
        clock: Clock,
        cleanup: Harness,
    ) -> None:
        self.sessions = sessions
        self.cleanup = cleanup
        self.fixtures = fixtures
        self.client = client
        self.clock = clock
        self.normalization = FakeNormalizationClient()
        self.service = IngestionService(
            sessions,
            clock,
            SETTINGS,
            self.normalization,
            {Provider.FIXTURE: FixtureAdapter(fixtures)},
            app_env="dev",
        )
        self.name = f"pipeline-{uuid.uuid4().hex[:10]}"
        self.job_ids: list[str] = []
        self.records: list[dict[str, Any]] = json.loads(
            (BUNDLED_FIXTURES_DIR / "acme-sample.json").read_text(encoding="utf-8")
        )["jobs"]
        self.write()

    def write(self) -> None:
        (self.fixtures / f"{self.name}.json").write_text(
            json.dumps({"jobs": self.records}, ensure_ascii=False), encoding="utf-8"
        )

    async def run(self) -> Any:
        self.clock.now += timedelta(days=1)
        return await self.service.run_external_job_ingestion(
            trigger=IngestionTrigger.SCHEDULED, actor_id=None
        )

    async def queue(self, source_id: str) -> list[dict[str, Any]]:
        response = await self.client.get(Q, params={"source_id": source_id, "limit": 100})
        assert response.status_code == 200, response.text
        return response.json()["items"]  # type: ignore[no-any-return]


@pytest.fixture
async def pipeline(tmp_path: Path) -> AsyncIterator[Pipeline]:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    clock = Clock()
    app = create_app()

    async def session_override() -> AsyncIterator[AsyncSession]:
        async with sessions() as db:
            yield db

    app.dependency_overrides[get_current_session] = lambda: ADMIN
    app.dependency_overrides[get_session] = session_override
    app.dependency_overrides[get_clock] = lambda: clock
    shutil.copy(BUNDLED_FIXTURES_DIR / "acme-sample.json", tmp_path / "acme-sample.json")
    harness = Harness(sessions)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        p = Pipeline(sessions, tmp_path, client, clock, harness)
        try:
            yield p
        finally:
            async with sessions() as db, db.begin():
                await purge(db, load_metadata(), SPEC, {"jobs": set(p.job_ids)})
            await harness.purge()
            await engine.dispose()


async def test_the_whole_pipeline(pipeline: Pipeline) -> None:
    client = pipeline.client
    company = (await client.post(C, json={"display_name": "Acme Pipeline"})).json()
    source = (
        await client.post(
            f"{C}/{company['id']}/sources",
            json={"provider": "fixture", "source_identifier": pipeline.name},
        )
    ).json()
    pipeline.cleanup.company_ids.append(uuid.UUID(company["id"]))
    assert source["enabled"] is False
    first = await pipeline.run()
    assert first.sources_read == 0  # not Enabled yet: never read
    approved = await client.post(
        f"{C}/{company['id']}/sources/{source['id']}/approve", json={"note": "Local fixture"}
    )
    assert approved.json()["enabled"] is True

    first = await pipeline.run()
    assert (first.jobs_new, first.jobs_pending_review) == (4, 4)
    second = await pipeline.run()
    assert (second.jobs_new, second.jobs_changed, second.jobs_pending_review) == (0, 0, 0)  # 9.7
    queue = await pipeline.queue(source["id"])
    assert len(queue) == 4
    by_title = {item["title"]: item for item in queue}
    backend = by_title["Backend Engineer"]
    other = next(i for t, i in by_title.items() if t != "Backend Engineer")

    approve = await client.post(f"{Q}/{backend['id']}/approve", json={})
    assert approve.status_code == 200, approve.text
    job_id = approve.json()["linked_job_id"]
    pipeline.job_ids.append(job_id)
    reject = await client.post(f"{Q}/{other['id']}/reject", json={"reason_code": "not_relevant"})
    assert reject.status_code == 200
    assert len(await pipeline.queue(source["id"])) == 2

    # The Linked_Job is an ordinary Job on the existing contract, unchanged (19.1, 19.5).
    key = get_settings().job_internal_api_key
    contract = await client.get(f"/internal/v1/jobs/{job_id}", headers={"X-Internal-Api-Key": key})
    assert contract.status_code == 200, contract.text
    body = contract.json()
    assert body["status"] == "Open" and body["source"] == "HL_Posted"
    assert not any("external" in k or "source_content" in k for k in body)
    third = await pipeline.run()
    assert third.jobs_pending_review == 0  # the Linked_Job was created once

    # A material change comes back to the queue as a change review (13.1).
    changed = response_for("Backend Engineer")
    changed["description"] = field("We now build the routing engine too.")
    pipeline.normalization.overrides["Backend Engineer"] = changed
    pipeline.records[0]["content"] += "\nWe now build the routing engine too."
    pipeline.write()
    await pipeline.run()
    kinds = {i["title"]: i["kind"] for i in await pipeline.queue(source["id"])}
    assert kinds["Backend Engineer"] == "change"

    # The job disappears: Missing, then Expired, and the Linked_Job is closed (14.5).
    pipeline.records = pipeline.records[1:]
    pipeline.write()
    await pipeline.run()
    await pipeline.run()
    async with pipeline.sessions() as db:
        job = await db.get(Job, uuid.UUID(job_id))
        assert job is not None
        assert (job.status, job.closed_reason) == (JobStatus.CLOSED, JobReason.EXPIRED)
    queue_titles = {i["title"] for i in await pipeline.queue(source["id"])}
    assert "Backend Engineer" not in queue_titles  # the expired change review left the queue
