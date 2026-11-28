"""The public list answers within 1 second at the 95th percentile with 1,000
open jobs (public-job-board NFR 1.1). Marked ``slow``; needs ``DATABASE_URL``."""

import os
import statistics
import time
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.rate_limit import RateLimiter
from app.db.session import get_session
from app.main import create_app
from app.models.enums import EmploymentType, JobSource, JobStatus, Seniority, SkillKind
from app.models.job import Job
from app.models.job_skill import JobSkill
from tests.conftest import requires_db

pytestmark = [pytest.mark.integration, pytest.mark.slow, requires_db]

JOBS = 1_000
REQUESTS = 60
NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    app = create_app()
    app.state.public_rate_limiter = RateLimiter(10_000)
    engine = create_async_engine(os.environ["DATABASE_URL"])
    async with engine.connect() as connection:
        outer = await connection.begin()
        db = AsyncSession(
            bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        for n in range(JOBS):
            job = Job(
                id=uuid.uuid4(),
                title=f"Engineer {n}",
                company_name=f"Company {n % 50}",
                location=("Haifa", "Tel Aviv", "Nazareth")[n % 3],
                is_remote=n % 4 == 0,
                employment_type=EmploymentType.FULL_TIME,
                seniority=(Seniority.JUNIOR, Seniority.MID, Seniority.SENIOR)[n % 3],
                description="Build and run our services.",
                application_link="https://example.org/jobs/1",
                source=JobSource.REFERRAL if n % 5 == 0 else JobSource.HL_POSTED,
                posted_by=uuid.uuid4(),
                expiry_date=date(2027, 6, 1),
                status=JobStatus.OPEN,
                revision=1,
                created_at=NOW - timedelta(minutes=n),
                updated_at=NOW,
            )
            job.skills = [
                JobSkill(kind=SkillKind.REQUIRED, position=0, name="Python", name_key="python")
            ]
            db.add(job)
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


async def test_list_p95_under_one_second(client: AsyncClient) -> None:
    queries: list[dict[str, str]] = [
        {},
        {"q": "engineer 9"},
        {"location": "haifa"},
        {"seniority": "Senior"},
    ]
    timings: list[float] = []
    for i in range(REQUESTS):
        params: dict[str, str | int] = {"limit": 20, **queries[i % len(queries)]}
        start = time.perf_counter()
        response = await client.get("/public/jobs", params=params)
        timings.append(time.perf_counter() - start)
        assert response.status_code == 200
    p95 = statistics.quantiles(timings, n=20)[-1]
    assert p95 < 1.0, f"p95 {p95:.3f}s"
