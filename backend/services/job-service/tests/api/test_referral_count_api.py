"""The Referral_Count on the job representations, with a faked Referral_Count_Source
(applications-external-flow 11.9; referrers-and-jobs 13).

Only the Referrer's own-job representation carries the count. A failing source
shows ``unavailable`` and never fails the request. HL_Admin and Candidate
representations never carry it. Runs against the real database inside a
transaction that is rolled back.
"""

import os
import uuid
from collections.abc import AsyncIterator, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.clients.candidate import LifecycleOutcome, LifecycleState
from app.clients.referral_counts import ReferralCountUnavailableError
from app.core.config import get_settings
from app.db.session import get_session
from app.main import create_app
from app.services.session import ApprovalState, ReferrerStanding, Role, Session
from tests.conftest import requires_db

pytestmark = [pytest.mark.integration, requires_db]

REFERRER = Session(account_id=uuid.uuid4(), role=Role.REFERRER)
ADMIN = Session(account_id=uuid.uuid4(), role=Role.HL_ADMIN)
CANDIDATE = Session(account_id=uuid.uuid4(), role=Role.CANDIDATE)
TOKENS = {"referrer": REFERRER, "admin": ADMIN, "candidate": CANDIDATE}


class FakeIdentity:
    async def resolve_session(self, credentials: str) -> Session:
        return TOKENS[credentials]

    async def get_standing(self, account_id: uuid.UUID) -> ReferrerStanding:
        return ReferrerStanding(
            account_id=account_id,
            approval_state=ApprovalState.APPROVED,
            full_name="Sara Haddad",
            company_name="Acme",
        )

    async def get_standings(
        self, account_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, ReferrerStanding]:
        return {i: await self.get_standing(i) for i in account_ids}


class FakeCandidate:
    async def get_own_lifecycle(self, credentials: str) -> LifecycleOutcome:
        return LifecycleState("Approved_Active")


class FakeCounts:
    """What a configured `http` source would return, or its failure."""

    def __init__(self) -> None:
        self.counts: dict[uuid.UUID, int] = {}
        self.fail = False
        self.calls: list[list[uuid.UUID]] = []

    async def get_counts(self, job_ids: Sequence[uuid.UUID]) -> Mapping[uuid.UUID, int]:
        self.calls.append(list(job_ids))
        if self.fail:
            raise ReferralCountUnavailableError("application-service request failed")
        return {i: self.counts[i] for i in job_ids if i in self.counts}


class Harness:
    def __init__(self, client: AsyncClient, counts: FakeCounts) -> None:
        self.client = client
        self.counts = counts

    async def create_job(self) -> uuid.UUID:
        expiry = (datetime.now(UTC) + timedelta(days=30)).date().isoformat()
        response = await self.client.post(
            "/referrer/jobs",
            json={
                "title": "Backend Engineer",
                "company_name": "Acme",
                "location": "Haifa",
                "employment_type": "Full_Time",
                "seniority": "Mid",
                "description": "Build and run our Python services.",
                "required_skills": ["Python"],
                "application_link": "https://acme.example/careers/backend?ref=sara",
                "expiry_date": expiry,
            },
            headers=_auth("referrer"),
        )
        assert response.status_code == 201, response.text
        return uuid.UUID(response.json()["id"])


def _auth(who: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {who}"}


@pytest.fixture
async def harness(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Harness]:
    monkeypatch.setenv("REFERRAL_COUNT_SOURCE_KIND", "http")
    get_settings.cache_clear()
    app = create_app()
    counts = FakeCounts()
    app.state.identity_client = FakeIdentity()
    app.state.candidate_client = FakeCandidate()
    app.state.referral_count_source = counts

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
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                yield Harness(client, counts)
        finally:
            await db.close()
            await outer.rollback()
    await engine.dispose()
    get_settings.cache_clear()


def _has_key(value: Any, key: str) -> bool:
    if isinstance(value, dict):
        return key in value or any(_has_key(v, key) for v in value.values())
    if isinstance(value, list):
        return any(_has_key(v, key) for v in value)
    return False


async def test_referrer_sees_the_integer_from_the_source(harness: Harness) -> None:
    job_id = await harness.create_job()
    harness.counts.counts[job_id] = 3

    one = await harness.client.get(f"/referrer/jobs/{job_id}", headers=_auth("referrer"))
    assert one.status_code == 200
    assert one.json()["referral_count"] == {"available": True, "count": 3}

    listing = await harness.client.get("/referrer/jobs", headers=_auth("referrer"))
    assert listing.status_code == 200
    by_id = {item["id"]: item for item in listing.json()["items"]}
    assert by_id[str(job_id)]["referral_count"] == {"available": True, "count": 3}
    # Only ids in the Referrer's own scope are ever asked for.
    assert all(job_id in call for call in harness.counts.calls)


async def test_a_zero_count_is_shown_as_zero_not_unavailable(harness: Harness) -> None:
    job_id = await harness.create_job()
    harness.counts.counts[job_id] = 0
    response = await harness.client.get(f"/referrer/jobs/{job_id}", headers=_auth("referrer"))
    assert response.json()["referral_count"] == {"available": True, "count": 0}


async def test_a_failing_source_shows_unavailable_and_the_request_succeeds(
    harness: Harness,
) -> None:
    job_id = await harness.create_job()
    harness.counts.fail = True

    one = await harness.client.get(f"/referrer/jobs/{job_id}", headers=_auth("referrer"))
    listing = await harness.client.get("/referrer/jobs", headers=_auth("referrer"))

    assert one.status_code == 200 and listing.status_code == 200
    assert one.json()["referral_count"] == {"available": False, "count": None}
    assert one.json()["title"] == "Backend Engineer"  # the rest of the job is intact


async def test_a_job_missing_from_the_source_reads_as_unavailable(harness: Harness) -> None:
    job_id = await harness.create_job()  # the source returns no entry for it
    response = await harness.client.get(f"/referrer/jobs/{job_id}", headers=_auth("referrer"))
    assert response.json()["referral_count"] == {"available": False, "count": None}


async def test_admin_and_candidate_representations_never_carry_the_count(
    harness: Harness,
) -> None:
    job_id = await harness.create_job()
    harness.counts.counts[job_id] = 7
    harness.counts.calls.clear()

    for who, path in (
        ("admin", f"/admin/jobs/{job_id}"),
        ("admin", "/admin/jobs"),
        ("candidate", f"/candidate/jobs/{job_id}"),
        ("candidate", "/candidate/jobs"),
    ):
        response = await harness.client.get(path, headers=_auth(who))
        assert response.status_code == 200, (path, response.text)
        assert not _has_key(response.json(), "referral_count"), path
    assert harness.counts.calls == []  # the source is not even consulted for them
