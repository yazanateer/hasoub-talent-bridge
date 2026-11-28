"""The public job board API over the real database (public-job-board 1, 2, 4, NFR 2)."""

import os
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.api.deps import get_clock
from app.core.rate_limit import RateLimiter
from app.db.session import get_session
from app.main import create_app
from app.models.enums import (
    EmploymentType,
    JobReason,
    JobSource,
    JobStatus,
    Seniority,
    SkillKind,
)
from app.models.job import Job
from app.models.job_skill import JobSkill
from app.schemas.job_public import JobPublicListItem, JobPublicRead
from tests.conftest import requires_db

pytestmark = [pytest.mark.integration, requires_db]

BASE = "/public/jobs"
NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
TODAY = NOW.date()
CARD_KEYS = set(JobPublicListItem.model_fields)
PAGE_KEYS = set(JobPublicRead.model_fields)
PRIVATE_KEYS = {
    "application_link",
    "salary",
    "salary_min",
    "salary_max",
    "posted_by",
    "source",
    "status",
    "revision",
    "nice_to_have_skills",
    "referral_count",
    "history",
}


class Harness:
    def __init__(self, client: AsyncClient, db: AsyncSession, app: Any) -> None:
        self.client = client
        self.db = db
        self.app = app
        self._n = 0

    async def job(
        self,
        title: str = "Backend Engineer",
        *,
        company: str = "Acme",
        location: str = "Haifa",
        remote: bool = False,
        seniority: Seniority = Seniority.MID,
        source: JobSource = JobSource.HL_POSTED,
        status: JobStatus = JobStatus.OPEN,
        expiry: date = date(2027, 1, 1),
        skills: tuple[str, ...] = ("Python",),
    ) -> Job:
        self._n += 1
        closed = status is JobStatus.CLOSED
        job = Job(
            id=uuid.uuid4(),
            title=title,
            company_name=company,
            location=location,
            is_remote=remote,
            employment_type=EmploymentType.FULL_TIME,
            seniority=seniority,
            description="Build and run our services.",
            salary_min=10_000,
            salary_max=20_000,
            salary_currency="ILS",
            application_link="https://acme.example/careers/1?ref=sara",
            source=source,
            posted_by=uuid.uuid4(),
            expiry_date=expiry,
            status=status,
            revision=1,
            closed_reason=JobReason.CLOSED if closed else None,
            closed_at=NOW if closed else None,
            created_at=NOW - timedelta(days=30) + timedelta(minutes=self._n),
            updated_at=NOW,
        )
        job.skills = [
            JobSkill(kind=SkillKind.REQUIRED, position=i, name=name, name_key=name.lower())
            for i, name in enumerate(skills)
        ] + [JobSkill(kind=SkillKind.NICE_TO_HAVE, position=0, name="Go", name_key="go")]
        self.db.add(job)
        await self.db.commit()
        return job

    async def ids(self, query: str = "") -> list[str]:
        response = await self.client.get(f"{BASE}{query}")
        assert response.status_code == 200, response.text
        return [item["id"] for item in response.json()["items"]]


@pytest.fixture
async def harness() -> AsyncIterator[Harness]:
    app = create_app()
    app.dependency_overrides[get_clock] = lambda: lambda: NOW
    engine = create_async_engine(os.environ["DATABASE_URL"])
    async with engine.connect() as connection:
        outer = await connection.begin()
        db = AsyncSession(
            bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
        )

        async def session() -> AsyncIterator[AsyncSession]:
            yield db

        app.dependency_overrides[get_session] = session
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
                yield Harness(c, db, app)
        finally:
            await db.close()
            await outer.rollback()
    await engine.dispose()


async def test_only_open_unexpired_jobs_newest_first(harness: Harness) -> None:
    older = await harness.job("Older")
    newer = await harness.job("Newer")
    await harness.job("Paused", status=JobStatus.PAUSED)
    await harness.job("Closed", status=JobStatus.CLOSED)
    await harness.job("Expired", expiry=TODAY - timedelta(days=1))
    last_day = await harness.job("Last day", expiry=TODAY)

    assert await harness.ids() == [str(last_day.id), str(newer.id), str(older.id)]


async def test_paging_is_stable(harness: Harness) -> None:
    jobs = [await harness.job(f"Job {i}") for i in range(5)]
    expected = [str(j.id) for j in reversed(jobs)]
    seen: list[str] = []
    cursor: str | None = None
    while True:
        params: dict[str, Any] = {"limit": 2}
        if cursor:
            params["cursor"] = cursor
        body = (await harness.client.get(BASE, params=params)).json()
        seen += [item["id"] for item in body["items"]]
        cursor = body["next_cursor"]
        if cursor is None:
            break
    assert seen == expected


async def test_search_and_filters(harness: Harness) -> None:
    react = await harness.job("Frontend Developer", skills=("React",), location="Tel Aviv")
    python = await harness.job("Data Engineer", company="Datum", skills=("Python",))
    remote = await harness.job("QA Engineer", remote=True, seniority=Seniority.JUNIOR)

    assert await harness.ids("?q=react") == [str(react.id)]
    assert await harness.ids("?q=datum") == [str(python.id)]
    assert await harness.ids("?q=frontend") == [str(react.id)]
    assert await harness.ids("?location=tel") == [str(react.id)]
    assert await harness.ids("?is_remote=true") == [str(remote.id)]
    assert await harness.ids("?seniority=Junior") == [str(remote.id)]
    assert await harness.ids("?q=100%25") == []
    for bad in ("?seniority=Boss", "?limit=0", "?limit=101", "?cursor=nope", "?is_remote=maybe"):
        assert (await harness.client.get(f"{BASE}{bad}")).status_code == 422, bad


async def test_cards_and_pages_carry_only_public_fields(harness: Harness) -> None:
    hl = await harness.job("HL job")
    referral = await harness.job("Referral job", source=JobSource.REFERRAL)

    items = (await harness.client.get(BASE)).json()["items"]
    assert all(set(item) == CARD_KEYS for item in items)
    by_id = {item["id"]: item for item in items}
    assert by_id[str(referral.id)]["referral_available"] is True
    assert by_id[str(hl.id)]["referral_available"] is False

    for job in (hl, referral):
        response = await harness.client.get(f"{BASE}/{job.id}")
        assert response.status_code == 200
        body = response.json()
        assert set(body) == PAGE_KEYS
        assert not PRIVATE_KEYS & set(body)
        assert body["required_skills"] == ["Python"]
        assert "ref=sara" not in response.text and "acme.example" not in response.text
        assert response.headers["cache-control"] == "public, max-age=60"
        assert "set-cookie" not in response.headers


async def test_not_open_jobs_answer_job_not_open(harness: Harness) -> None:
    paused = await harness.job("Paused", status=JobStatus.PAUSED)
    closed = await harness.job("Closed", status=JobStatus.CLOSED)
    expired = await harness.job("Expired", expiry=TODAY - timedelta(days=1))
    for job_id in (paused.id, closed.id, expired.id, uuid.uuid4()):
        response = await harness.client.get(f"{BASE}/{job_id}")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "job_not_open"
        assert "Paused" not in response.text and "Closed" not in response.text
    assert (await harness.client.get(f"{BASE}/not-a-uuid")).status_code == 422


async def test_no_session_needed_and_any_header_is_ignored(harness: Harness) -> None:
    job = await harness.job()
    for headers in ({}, {"Authorization": "Bearer nope"}, {"Authorization": "Basic x"}):
        assert (await harness.client.get(BASE, headers=headers)).status_code == 200
        assert (await harness.client.get(f"{BASE}/{job.id}", headers=headers)).status_code == 200


async def test_too_many_requests(harness: Harness) -> None:
    harness.app.state.public_rate_limiter = RateLimiter(2, lambda: NOW)
    assert (await harness.client.get(BASE)).status_code == 200
    assert (await harness.client.get(BASE)).status_code == 200
    refused = await harness.client.get(BASE)
    assert refused.status_code == 429
    assert refused.json()["error"]["code"] == "too_many_requests"
    assert refused.headers["retry-after"] == "60"


async def test_there_is_no_write_route(harness: Harness) -> None:
    job = await harness.job()
    for method, path in (
        ("POST", BASE),
        ("PUT", f"{BASE}/{job.id}"),
        ("PATCH", f"{BASE}/{job.id}"),
        ("DELETE", f"{BASE}/{job.id}"),
    ):
        assert (await harness.client.request(method, path)).status_code == 405
