"""Who can read a Match, and what reading or computing one may change
(public-job-board-cv-match 5.2, 6.1 to 6.4, 6.6, 10.1, 10.2, 15.5).

The session and role tests run over the real app with a service that fails on any
call, so a refused request provably reaches no Match data. The data tests run the
real services against the test database; only the peers are fakes.
"""

from collections.abc import AsyncIterator
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_match_service
from app.core.config import get_settings
from app.db.base import Base
from app.main import create_app
from app.models import CandidateSnapshot, MatchResult
from app.services.session import Role, Session
from tests.conftest import requires_db
from tests.fakes import FakeIdentity
from tests.worker.matching_env import WorkerEnv

JOB = {"required_skills": ["sql", "fastapi"], "nice_to_have_skills": []}
OWN_FIELDS = {"job", "score", "band", "explanation", "stale", "computed_at"}


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


class _ForbiddenToCall:
    """A match service that records any use; a refused request must not reach it."""

    def __init__(self) -> None:
        self.calls = 0

    async def list_self(self, **_: Any) -> Any:
        self.calls += 1
        raise AssertionError("Match data was read for a refused request")

    get_self = list_self


@pytest.fixture
async def guarded(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[tuple[AsyncClient, Any]]:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy")
    get_settings.cache_clear()
    app = create_app()
    app.state.identity_client = FakeIdentity()
    service = _ForbiddenToCall()
    app.dependency_overrides[get_match_service] = lambda: service
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client, service


MATCH_PATHS = ["/matches/me", "/matches/me/jobs/job-1"]


# --- 6.1: no usable session is 401 and no Match data -------------------------------


@pytest.mark.parametrize("path", MATCH_PATHS)
@pytest.mark.parametrize(
    "headers",
    [
        {},
        _auth("malformed"),
        _auth("expired-session-token"),
        _auth("revoked-session-token"),
        {"Authorization": "Token candidate-token"},
        {"Authorization": "Bearer"},
    ],
    ids=["none", "malformed", "expired", "revoked", "wrong-scheme", "empty-bearer"],
)
async def test_no_malformed_expired_or_revoked_session_is_401_with_no_match_data(
    guarded: tuple[AsyncClient, Any], path: str, headers: dict[str, str]
) -> None:
    client, service = guarded

    response = await client.get(path, headers=headers)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"
    assert "score" not in response.text and "band" not in response.text
    assert service.calls == 0


# --- 6.2: other roles are 403 and no Match data -------------------------------------


@pytest.mark.parametrize("path", MATCH_PATHS)
@pytest.mark.parametrize("token", ["referrer-token", "admin-token"])
async def test_a_referrer_and_an_hl_admin_are_403_with_no_match_data(
    guarded: tuple[AsyncClient, Any], path: str, token: str
) -> None:
    client, service = guarded

    response = await client.get(path, headers=_auth(token))

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"
    assert "score" not in response.text and "band" not in response.text
    assert service.calls == 0


# --- the data tests ------------------------------------------------------------------


class Api:
    def __init__(self, env: WorkerEnv, client: AsyncClient) -> None:
        self.env = env
        self.client = client

    async def get(self, path: str, token: str) -> Any:
        return await self.client.get(path, headers=_auth(token))


@pytest.fixture
async def api(db_session: AsyncSession) -> AsyncIterator[Api]:
    env = WorkerEnv(db_session)
    app = create_app()
    app.state.identity_client = FakeIdentity(
        {
            "candidate-token": Session(account_identifier="acc-candidate", role=Role.CANDIDATE),
            "other-token": Session(account_identifier="acc-other", role=Role.CANDIDATE),
        }
    )
    app.dependency_overrides[get_match_service] = lambda: env.service
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield Api(env, client)


async def _count(db: AsyncSession, record_id: str) -> int:
    return int(
        await db.scalar(
            select(func.count()).select_from(MatchResult).where(MatchResult.record_id == record_id)
        )
        or 0
    )


@pytest.mark.integration
@requires_db
async def test_a_candidate_gets_only_their_own_matches_with_count_and_shape(api: Api) -> None:
    """6.3: the list is the caller's alone, its length is its count, and it has no paging."""
    env = api.env
    mine = await env.candidate(account="acc-candidate")
    theirs = await env.candidate(account="acc-other", full_name="Sam Other")
    first = await env.job(**JOB)
    second = await env.job(required_skills=["go"], nice_to_have_skills=[])
    for record_id in (mine, theirs):
        for job_id in (first, second):
            await env.service.compute(record_id=record_id, job_id=job_id)
    await env.service.compute(record_id=theirs, job_id=first)  # a repeat adds no row

    response = await api.get("/matches/me", "candidate-token")

    assert response.status_code == 200
    body = response.json()
    assert isinstance(body, list)  # a bare list: no count or paging wrapper to leak a total
    assert len(body) == await _count(env.db, mine) == 2
    assert {m["job"]["job_id"] for m in body} == {first, second}
    assert all(set(m) == OWN_FIELDS for m in body)
    assert "Sam Other" not in response.text and theirs not in response.text
    other = (await api.get("/matches/me", "other-token")).json()
    assert len(other) == await _count(env.db, theirs) == 2


@pytest.mark.integration
@requires_db
async def test_another_candidates_match_and_an_unknown_id_answer_the_same(api: Api) -> None:
    """6.4: a Match that is not yours is indistinguishable from one that does not exist."""
    env = api.env
    await env.candidate(account="acc-candidate")
    theirs = await env.candidate(account="acc-other")
    job_id = await env.job(**JOB)
    await env.service.compute(record_id=theirs, job_id=job_id)
    assert (await api.get(f"/matches/me/jobs/{job_id}", "other-token")).status_code == 200

    not_mine = await api.get(f"/matches/me/jobs/{job_id}", "candidate-token")
    unknown = await api.get("/matches/me/jobs/job-does-not-exist", "candidate-token")

    assert not_mine.status_code == unknown.status_code == 404
    assert not_mine.json() == unknown.json()
    assert not_mine.headers["content-type"] == unknown.headers["content-type"]
    assert "score" not in not_mine.text


@pytest.mark.integration
@requires_db
async def test_an_unconfirmed_cv_is_not_confirmed_with_zero_matches_and_none_stored(
    api: Api,
) -> None:
    """5.2, 6.6: no Confirmed_CV means no Match entries, no scores and nothing stored."""
    env = api.env
    record_id = await env.candidate(account="acc-candidate", facts=None)
    job_id = await env.job(**JOB)

    listed = await api.get("/matches/me", "candidate-token")
    one = await api.get(f"/matches/me/jobs/{job_id}", "candidate-token")
    computed = await env.service.compute(record_id=record_id, job_id=job_id)
    await env.score_all()

    assert listed.status_code == one.status_code == 200
    assert listed.json() == one.json() == {"status": "cv_not_confirmed"}
    assert computed is None
    assert await _count(env.db, record_id) == 0
    assert env.model.calls == 0  # nothing was sent to the model either
    assert (await api.get("/matches/me", "candidate-token")).json() == {
        "status": "cv_not_confirmed"
    }


@pytest.mark.integration
@requires_db
async def test_computing_or_reading_a_match_changes_no_lifecycle_state_and_makes_no_application(
    api: Api,
) -> None:
    """10.1, 10.2, 15.5: scores are only sort order and information."""
    env = api.env
    record_id = await env.candidate(account="acc-candidate")
    job_id = await env.job(**JOB)

    async def lifecycle() -> str:
        row = await env.db.scalar(
            select(CandidateSnapshot.lifecycle_state)
            .where(CandidateSnapshot.record_id == record_id)
            .execution_options(populate_existing=True)
        )
        assert row is not None
        return str(row)

    before = await lifecycle()
    profile_before = env.world.records[record_id]

    await env.service.compute(record_id=record_id, job_id=job_id)
    await env.drain()
    for path in ("/matches/me", f"/matches/me/jobs/{job_id}"):
        assert (await api.get(path, "candidate-token")).status_code == 200

    assert before == await lifecycle() == "Approved_Active"
    assert env.world.records[record_id] == profile_before  # nothing written back to the owner
    assert env.owner.timeline_events == [] and env.owner.reports == []
    # This service holds no application data at all, so a read cannot create one.
    assert not [name for name in Base.metadata.tables if "application" in name]
