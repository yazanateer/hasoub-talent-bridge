"""The job-service Admin_Workspace routes over HTTP
(admin-dashboard-and-analytics 2.3-2.6, 2.9, 5, 6.5, 7.1-7.4, 7.6).

A rolled-back database and injected sessions; each check looks at this test's
own jobs, since other suites may leave rows behind.
"""

import os
import uuid
from collections.abc import AsyncIterator, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.api.deps import (
    get_clock,
    get_current_session,
    get_identity_client,
    get_job_application_count_source,
)
from app.clients.identity import IdentityUnavailableError
from app.clients.job_application_counts import (
    JobApplicationCounts,
    JobApplicationCountUnavailableError,
)
from app.db.session import get_session
from app.main import create_app
from app.models.enums import EmploymentType, JobReason, JobSource, JobStatus, Seniority
from app.models.job import Job
from app.services.session import ApprovalState, ReferrerStanding, Role, Session
from tests.conftest import requires_db

pytestmark = [pytest.mark.integration, requires_db]

BASE = "/admin/dashboard"
NOW = datetime(2026, 11, 28, 10, 0, tzinfo=UTC)  # 12:00 in Israel
TODAY = date(2026, 11, 28)
ADMIN = Session(account_id=uuid.uuid4(), role=Role.HL_ADMIN)


class FakeCounts:
    def __init__(self) -> None:
        self.counts: dict[uuid.UUID, JobApplicationCounts] = {}
        self.fail = False
        self.calls: list[list[uuid.UUID]] = []

    async def get_counts(
        self, job_ids: Sequence[uuid.UUID]
    ) -> Mapping[uuid.UUID, JobApplicationCounts]:
        self.calls.append(list(job_ids))
        if self.fail:
            raise JobApplicationCountUnavailableError("application-service request failed")
        return {
            i: self.counts.get(i, JobApplicationCounts(interested=0, submitted=0)) for i in job_ids
        }


class FakeIdentity:
    def __init__(self) -> None:
        self.names: dict[uuid.UUID, str] = {}
        self.fail = False

    async def get_standings(
        self, account_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, ReferrerStanding]:
        if self.fail:
            raise IdentityUnavailableError("identity-service request failed")
        return {
            i: ReferrerStanding(
                account_id=i,
                approval_state=ApprovalState.APPROVED,
                full_name=self.names[i],
                company_name="Acme",
            )
            for i in account_ids
            if i in self.names
        }


class Harness:
    def __init__(self, app: FastAPI, client: AsyncClient, db: AsyncSession) -> None:
        self.app = app
        self.client = client
        self.db = db
        self.counts = FakeCounts()
        self.identity = FakeIdentity()
        self.ids: set[str] = set()
        app.dependency_overrides[get_clock] = lambda: lambda: NOW
        app.dependency_overrides[get_job_application_count_source] = lambda: self.counts
        app.dependency_overrides[get_identity_client] = lambda: self.identity
        self.act_as(ADMIN)

    def act_as(self, session: Session | None) -> None:
        if session is None:
            self.app.dependency_overrides.pop(get_current_session, None)
        else:
            self.app.dependency_overrides[get_current_session] = lambda: session

    async def get(self, path: str, **params: Any) -> Any:
        return await self.client.get(f"{BASE}{path}", params=params)

    async def job(
        self,
        title: str,
        *,
        age_days: float = 1,
        expiry: date = date(2027, 6, 1),
        status: JobStatus = JobStatus.OPEN,
        source: JobSource = JobSource.HL_POSTED,
        posted_by: uuid.UUID | None = None,
    ) -> Job:
        closed = status is JobStatus.CLOSED
        job = Job(
            id=uuid.uuid4(),
            title=title,
            company_name="Acme",
            location="Haifa",
            is_remote=False,
            employment_type=EmploymentType.FULL_TIME,
            seniority=Seniority.MID,
            description="Build things.",
            application_link="https://acme.example/jobs/1?ref=secret",
            source=source,
            posted_by=posted_by or uuid.uuid4(),
            expiry_date=expiry,
            status=status,
            revision=1,
            closed_reason=JobReason.CLOSED if closed else None,
            closed_at=NOW if closed else None,
            created_at=NOW - timedelta(days=age_days),
            updated_at=NOW,
        )
        self.db.add(job)
        await self.db.commit()
        self.ids.add(str(job.id))
        return job

    def mine(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [i for i in items if i["job_id"] in self.ids]


@pytest.fixture
async def h() -> AsyncIterator[Harness]:
    app = create_app()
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
                yield Harness(app, c, db)
        finally:
            await db.close()
            await outer.rollback()
    await engine.dispose()


# --- Needs_Attention ----------------------------------------------------------------


async def test_no_interest_rule_boundary(h: Harness) -> None:
    old = await h.job("Old", age_days=7)
    await h.job("Young", age_days=6.99)
    wanted = await h.job("Wanted", age_days=30)
    h.counts.counts[wanted.id] = JobApplicationCounts(interested=1, submitted=0)
    await h.job("Paused", age_days=30, status=JobStatus.PAUSED)

    items = h.mine((await h.get("/attention/jobs", rule="job_no_interest")).json())

    assert [(i["title"], i["rule"], i["days"]) for i in items] == [("Old", "job_no_interest", 7)]
    assert items[0]["job_id"] == str(old.id)


async def test_expiring_rule_boundary_in_the_business_day(h: Harness) -> None:
    await h.job("Today", expiry=TODAY)
    await h.job("Seven", expiry=TODAY + timedelta(days=7))
    await h.job("Eight", expiry=TODAY + timedelta(days=8))
    await h.job("Closed", expiry=TODAY + timedelta(days=2), status=JobStatus.CLOSED)

    items = h.mine((await h.get("/attention/jobs", rule="job_expiring")).json())

    assert sorted((i["title"], i["days"]) for i in items) == [("Seven", 7), ("Today", 0)]


async def test_a_job_matching_both_rules_appears_once_per_rule(h: Harness) -> None:
    both = await h.job("Both", age_days=10, expiry=TODAY + timedelta(days=3))

    items = h.mine((await h.get("/attention/jobs")).json())

    assert sorted(i["rule"] for i in items if i["job_id"] == str(both.id)) == [
        "job_expiring",
        "job_no_interest",
    ]


async def test_counts_unavailable_refuses_only_the_no_interest_rule(h: Harness) -> None:
    await h.job("Expiring", age_days=10, expiry=TODAY + timedelta(days=1))
    h.counts.fail = True

    for params in ({}, {"rule": "job_no_interest"}):
        response = await h.get("/attention/jobs", **params)
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "counts_unavailable"
    expiring = await h.get("/attention/jobs", rule="job_expiring")
    assert expiring.status_code == 200
    assert [i["title"] for i in h.mine(expiring.json())] == ["Expiring"]
    assert (await h.get("/attention/jobs", rule="nope")).status_code == 422


# --- Jobs_View ---------------------------------------------------------------------


async def test_overview_rows_expired_mark_names_and_sorts(h: Harness) -> None:
    referrer = uuid.uuid4()
    h.identity.names[referrer] = "Sara Haddad"
    soon = await h.job("Soon", expiry=TODAY + timedelta(days=2))
    late = await h.job(
        "Late", expiry=TODAY + timedelta(days=40), source=JobSource.REFERRAL, posted_by=referrer
    )
    expired = await h.job("Expired", expiry=TODAY - timedelta(days=1))
    h.counts.counts[soon.id] = JobApplicationCounts(interested=1, submitted=1)
    h.counts.counts[late.id] = JobApplicationCounts(interested=5, submitted=0)

    body = (await h.get("/jobs")).json()
    assert body["counts_available"] is True
    rows = {r["title"]: r for r in h.mine(body["rows"])}
    assert [r["title"] for r in h.mine(body["rows"])] == ["Expired", "Soon", "Late"]
    assert rows["Expired"]["expired"] is True and rows["Soon"]["expired"] is False
    assert rows["Late"]["posted_by_name"] == "Sara Haddad"
    assert rows["Soon"]["posted_by_name"] is None
    assert (rows["Late"]["interested"], rows["Late"]["submitted"]) == (5, 0)
    assert "ref=secret" not in str(body)

    by_interest = h.mine((await h.get("/jobs", sort="interested")).json()["rows"])
    assert [r["title"] for r in by_interest] == ["Late", "Soon", "Expired"]
    by_submitted = h.mine((await h.get("/jobs", sort="submitted")).json()["rows"])
    assert [r["title"] for r in by_submitted] == ["Soon", "Expired", "Late"]
    referral_only = h.mine((await h.get("/jobs", source="Referral")).json()["rows"])
    assert [r["job_id"] for r in referral_only] == [str(late.id)]
    assert str(expired.id) in {
        r["job_id"] for r in (await h.get("/jobs", status="Open")).json()["rows"]
    }


async def test_overview_without_counts_or_names(h: Harness) -> None:
    referrer = uuid.uuid4()
    h.identity.names[referrer] = "Sara Haddad"
    await h.job("Referral", source=JobSource.REFERRAL, posted_by=referrer)
    h.counts.fail = True
    h.identity.fail = True

    body = (await h.get("/jobs", sort="interested")).json()

    assert body["counts_available"] is False
    [row] = h.mine(body["rows"])
    assert row["interested"] is None and row["submitted"] is None
    assert row["posted_by_name"] is None


# --- Analytics ---------------------------------------------------------------------


async def test_referral_ranking_by_submitted(h: Harness) -> None:
    a = await h.job("A", source=JobSource.REFERRAL)
    b = await h.job("B", source=JobSource.REFERRAL)
    await h.job("HL", source=JobSource.HL_POSTED)
    h.counts.counts[b.id] = JobApplicationCounts(interested=4, submitted=3)
    h.counts.counts[a.id] = JobApplicationCounts(interested=2, submitted=1)

    ranks = h.mine((await h.get("/analytics/referral-jobs")).json())

    assert [(r["title"], r["submitted"]) for r in ranks] == [("B", 3), ("A", 1)]
    h.counts.fail = True
    assert (await h.get("/analytics/referral-jobs")).status_code == 503


# --- access ------------------------------------------------------------------------


@pytest.mark.parametrize("path", ["/attention/jobs", "/jobs", "/analytics/referral-jobs"])
async def test_only_hl_admin(h: Harness, path: str) -> None:
    for role in (Role.CANDIDATE, Role.REFERRER):
        h.act_as(Session(account_id=uuid.uuid4(), role=role))
        assert (await h.get(path)).status_code == 403
    h.act_as(None)
    assert (await h.get(path)).status_code == 401
    assert h.counts.calls == []
