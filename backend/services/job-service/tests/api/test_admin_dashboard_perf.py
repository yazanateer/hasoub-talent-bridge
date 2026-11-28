"""The job parts of the Home_Dashboard answer within 2 seconds at the 95th
percentile with 500 jobs (admin-dashboard-and-analytics NFR 1.1).
Marked ``slow``; needs ``DATABASE_URL``."""

import os
import statistics
import time
import uuid
from collections.abc import AsyncIterator, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta

import pytest
from app.clients.job_application_counts import JobApplicationCounts
from httpx import ASGITransport, AsyncClient
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.api.deps import (
    get_clock,
    get_current_session,
    get_job_application_count_source,
)
from app.db.session import get_session
from app.main import create_app
from app.models.enums import EmploymentType, JobSource, JobStatus, Seniority
from app.models.job import Job
from app.services.session import Role, Session
from tests.conftest import requires_db

pytestmark = [pytest.mark.integration, pytest.mark.slow, requires_db]

JOBS = 500
REQUESTS = 40
NOW = datetime(2026, 11, 28, 10, 0, tzinfo=UTC)


class Counts:
    async def get_counts(
        self, job_ids: Sequence[uuid.UUID]
    ) -> Mapping[uuid.UUID, JobApplicationCounts]:
        return {i: JobApplicationCounts(interested=0, submitted=0) for i in job_ids}


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    app = create_app()
    app.dependency_overrides[get_clock] = lambda: lambda: NOW
    app.dependency_overrides[get_job_application_count_source] = Counts
    app.dependency_overrides[get_current_session] = lambda: Session(
        account_id=uuid.uuid4(), role=Role.HL_ADMIN
    )
    engine = create_async_engine(os.environ["DATABASE_URL"])
    async with engine.connect() as connection:
        outer = await connection.begin()
        db = AsyncSession(
            bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        await db.execute(
            insert(Job),
            [
                {
                    "id": uuid.uuid4(),
                    "title": f"Engineer {n}",
                    "company_name": "Acme",
                    "location": "Haifa",
                    "is_remote": False,
                    "employment_type": EmploymentType.FULL_TIME,
                    "seniority": Seniority.MID,
                    "description": "Build things.",
                    "application_link": "https://acme.example/jobs/1",
                    "source": JobSource.HL_POSTED,
                    "posted_by": uuid.uuid4(),
                    "expiry_date": date(2026, 12, 1) + timedelta(days=n % 30),
                    "status": JobStatus.OPEN,
                    "revision": 1,
                    "created_at": NOW - timedelta(days=n % 20),
                    "updated_at": NOW,
                }
                for n in range(JOBS)
            ],
        )
        await db.commit()

        async def session() -> AsyncIterator[AsyncSession]:
            yield db

        app.dependency_overrides[get_session] = session
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
                yield c
        finally:
            await db.close()
            await outer.rollback()
    await engine.dispose()


async def test_home_dashboard_routes_p95_under_two_seconds(client: AsyncClient) -> None:
    requests = [
        ("/admin/dashboard/attention/jobs", {"rule": "job_no_interest"}),
        ("/admin/dashboard/attention/jobs", {"rule": "job_expiring"}),
        ("/admin/dashboard/jobs", {}),
    ]
    timings: list[float] = []
    for i in range(REQUESTS):
        path, params = requests[i % len(requests)]
        started = time.perf_counter()
        response = await client.get(path, params=params)
        timings.append(time.perf_counter() - started)
        assert response.status_code == 200, response.text
    p95 = statistics.quantiles(timings, n=20)[-1]
    assert p95 < 2.0, f"p95 {p95:.3f}s"
