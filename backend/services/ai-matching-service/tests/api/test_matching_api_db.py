"""The matching routes end to end: HTTP, the real services and the worker, one database.

An event arrives over HTTP, becomes a task, the worker computes, and the stored
results are read back over HTTP by a Candidate and by an HL_Admin. Only the peers
(candidate-service, the job source, identity-service) are fakes.
"""

from collections.abc import AsyncIterator
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_guidance_service,
    get_match_service,
    get_search_service,
    get_shortlist_service,
    get_task_service,
)
from app.main import create_app
from app.models import MatchTaskKind
from app.schemas.matching import is_self_safe
from app.services.invocations import LoggedModelClient
from app.services.search import SearchService
from tests.conftest import requires_db
from tests.fakes import FakeIdentity
from tests.services.test_matching_service import _NullSink
from tests.worker.matching_env import WorkerEnv

pytestmark = [pytest.mark.integration, requires_db]

INTERNAL = {"X-Internal-Key": "dev-internal-key"}
CANDIDATE = {"Authorization": "Bearer candidate-token"}  # account "acc-candidate"
ADMIN = {"Authorization": "Bearer admin-token"}
JOB = {"required_skills": ["sql", "terraform"], "nice_to_have_skills": []}


class Api:
    def __init__(self, env: WorkerEnv, client: AsyncClient) -> None:
        self.env = env
        self.client = client

    async def get(self, path: str, headers: dict[str, str]) -> Any:
        response = await self.client.get(path, headers=headers)
        assert response.status_code == 200, response.text
        return response


@pytest.fixture
async def api(db_session: AsyncSession) -> AsyncIterator[Api]:
    env = WorkerEnv(db_session)
    app = create_app()
    app.state.identity_client = FakeIdentity()
    search = SearchService(
        db_session,
        model=LoggedModelClient(env.model, _NullSink()),
        embeddings=env.sync._embeddings,
        notes=env.world.notes,
        min_similarity=0.25,
        page_size_max=100,
    )
    overrides = app.dependency_overrides
    overrides[get_match_service] = lambda: env.service
    overrides[get_guidance_service] = lambda: env.guidance
    overrides[get_search_service] = lambda: search
    overrides[get_shortlist_service] = lambda: env.shortlist
    overrides[get_task_service] = lambda: env.task_service
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield Api(env, client)


async def test_an_event_becomes_a_task_then_stored_results_both_roles_can_read(api: Api) -> None:
    env = api.env
    record_id = await env.candidate(account="acc-candidate")
    job_id = await env.job(**JOB)

    first = await api.client.post(
        "/internal/profile-events",
        json={"record_id": record_id, "facts_version_id": "facts-v1"},
        headers=INTERNAL,
    )
    again = await api.client.post(
        "/internal/profile-events", json={"record_id": record_id}, headers=INTERNAL
    )

    assert first.status_code == again.status_code == 202
    [task] = await env.tasks_of(kind=MatchTaskKind.CANDIDATE_CHANGED)  # one, not two
    assert (task.record_id, task.status.value) == (record_id, "queued")
    # Nothing is stored yet, and a page view never computes: the model is not called.
    assert (await api.get("/matches/me", CANDIDATE)).json() == []
    assert env.model.calls == 0

    await env.drain()

    own = (await api.get("/matches/me", CANDIDATE)).json()
    assert [m["job"]["job_id"] for m in own] == [job_id] and own[0]["stale"] is False
    assert is_self_safe(own)
    one = (await api.get(f"/matches/me/jobs/{job_id}", CANDIDATE)).json()
    assert one["score"] == own[0]["score"]
    ranking = (await api.get(f"/admin/jobs/{job_id}/ranking", ADMIN)).json()
    assert [row["record_id"] for row in ranking] == [record_id]
    assert ranking[0]["score"] == own[0]["score"]
    assert set(ranking[0]["explanation"]["components"]) == {
        "required",
        "nice_to_have",
        "semantic",
        "evidence",
    }
    calls = env.model.calls
    await api.get("/matches/me", CANDIDATE)
    await api.get(f"/admin/jobs/{job_id}/ranking", ADMIN)
    assert env.model.calls == calls  # reading is free (7.3)
    general = (await api.get("/guidance/me", CANDIDATE)).json()
    assert general["job"] is None and general["items"]
    per_job = (await api.get(f"/guidance/me/jobs/{job_id}", CANDIDATE)).json()
    assert per_job["job"]["job_id"] == job_id


async def test_a_job_event_over_http_scores_the_whole_pool(api: Api) -> None:
    env = api.env
    first = await env.candidate(account="acc-candidate")
    second = await env.candidate(key_skills=["Go"], summary="Systems work.")
    job_id = await env.job(**JOB)

    response = await api.client.post(
        "/internal/job-events",
        json={"job_id": job_id, "version": 3, "status": "Open"},
        headers=INTERNAL,
    )
    await env.drain()

    assert response.status_code == 202
    ranking = (await api.get(f"/admin/jobs/{job_id}/ranking", ADMIN)).json()
    assert {row["record_id"] for row in ranking} == {first, second}
    scores = [row["score"] for row in ranking]
    assert scores == sorted(scores, reverse=True)
    by_band = (await api.get(f"/admin/jobs/{job_id}/ranking?band=Stretch", ADMIN)).json()
    assert {row["band"] for row in by_band} <= {"Stretch"}
    per_candidate = (await api.get(f"/admin/candidates/{first}/matches", ADMIN)).json()
    assert [row["job"]["job_id"] for row in per_candidate] == [job_id]


async def test_a_note_helps_the_score_and_is_quoted_to_the_admin_only(api: Api) -> None:
    env = api.env
    record_id = await env.candidate(account="acc-candidate")
    job_id = await env.job(**JOB)
    await env.note(record_id, "Showed Terraform at the hackathon; calm under pressure.")
    await env.score_all()

    own = await api.get(f"/matches/me/jobs/{job_id}", CANDIDATE)
    admin = await api.get(f"/admin/jobs/{job_id}/ranking", ADMIN)
    per_candidate = await api.get(f"/admin/candidates/{record_id}/matches", ADMIN)

    for body in (own.text, (await api.get("/matches/me", CANDIDATE)).text):
        assert "hackathon" not in body and "calm under pressure" not in body
        assert '"note"' not in body and "components" not in body
    guidance = (await api.get(f"/guidance/me/jobs/{job_id}", CANDIDATE)).text
    assert "hackathon" not in guidance and '"note"' not in guidance
    for body in (admin.text, per_candidate.text):
        assert "hackathon" in body and '"kind":"note"' in body.replace(" ", "")
    assert own.json()["score"] == admin.json()[0]["score"]  # the real score, honestly worded


async def test_a_candidate_reads_only_their_own_record(api: Api) -> None:
    env = api.env
    await env.candidate(account="acc-candidate", full_name="Dana Mine")
    other = await env.candidate(account="acc-someone-else", full_name="Omar Theirs")
    job_id = await env.job(**JOB)
    await env.score_all()

    for path in ("/matches/me", f"/matches/me/jobs/{job_id}", "/guidance/me"):
        body = (await api.get(path, CANDIDATE)).text
        assert "Omar" not in body and other not in body and "Dana" not in body
    # Someone who is not a Candidate has no "own record" at all.
    response = await api.client.get("/matches/me", headers={"Authorization": "Bearer admin-token"})
    assert response.status_code == 403


async def test_a_candidate_without_a_confirmed_cv_gets_the_hint_not_a_score(api: Api) -> None:
    await api.env.candidate(account="acc-candidate", facts=None)
    await api.env.job(**JOB)

    for path in ("/matches/me", "/guidance/me"):
        assert (await api.get(path, CANDIDATE)).json() == {"status": "cv_not_confirmed"}


async def test_the_recommendation_flow_over_http(api: Api) -> None:
    env = api.env
    record_id = await env.candidate()
    job_id = await env.job(required_skills=["sql", "python", "go"], nice_to_have_skills=[])
    await env.score_all()
    url = f"/admin/jobs/{job_id}/shortlist"

    refused = await api.client.post(url, json={"record_id": record_id}, headers=ADMIN)
    assert refused.status_code == 409
    detail = refused.json()["error"]["detail"]
    assert detail["band"] in {"Possible_Fit", "Stretch"} and 0 <= detail["score"] < 70
    assert (await api.get(url, ADMIN)).json() == []  # nothing was written

    confirmed = await api.client.post(
        url, json={"record_id": record_id, "confirm_below_threshold": True}, headers=ADMIN
    )
    repeated = await api.client.post(
        url, json={"record_id": record_id, "confirm_below_threshold": True}, headers=ADMIN
    )

    assert confirmed.status_code == repeated.status_code == 201
    assert confirmed.json()["override"] is True
    listed = (await api.get(url, ADMIN)).json()
    assert [e["record_id"] for e in listed] == [record_id]
    assert len(env.owner.timeline_events) == 1  # one event for one override


async def test_recompute_over_http_marks_stale_then_the_worker_refreshes(api: Api) -> None:
    env = api.env
    await env.candidate()
    job_id = await env.job(**JOB)
    await env.score_all()
    calls = env.model.calls

    response = await api.client.post(f"/admin/jobs/{job_id}/ranking/recompute", headers=ADMIN)

    assert response.status_code == 202 and response.json()["marked"] == 1
    stale = (await api.get(f"/admin/jobs/{job_id}/ranking", ADMIN)).json()
    assert [row["stale"] for row in stale] == [True]  # still served, labelled (7.5)
    await env.drain()
    fresh = (await api.get(f"/admin/jobs/{job_id}/ranking", ADMIN)).json()
    assert [row["stale"] for row in fresh] == [False] and env.model.calls > calls


async def test_search_over_http_finds_the_candidate_and_says_why(api: Api) -> None:
    env = api.env
    record_id = await env.candidate(key_skills=["Terraform"], full_name="Dana Search")

    response = await api.client.post(
        "/admin/search", json={"filters": {"skills": ["terraform"]}}, headers=ADMIN
    )
    nothing = await api.client.post(
        "/admin/search", json={"filters": {"skills": ["cobol"]}}, headers=ADMIN
    )

    assert response.status_code == 200
    hits = {hit["record_id"]: hit for hit in response.json()["items"]}
    assert hits[record_id]["explanation"]["matched_filters"] == ["skills: terraform"]
    assert nothing.json()["no_match"] is True and nothing.json()["items"] == []


async def test_unknown_ids_are_404_and_leak_nothing(api: Api) -> None:
    for method, path, body in (
        ("GET", "/admin/jobs/nope/ranking", None),
        ("POST", "/admin/jobs/nope/ranking/recompute", None),
        ("GET", "/admin/jobs/nope/shortlist", None),
        ("POST", "/admin/jobs/nope/shortlist", {"record_id": "rec-x"}),
        ("GET", "/admin/candidates/nope/matches", None),
    ):
        response = await api.client.request(method, path, json=body, headers=ADMIN)
        assert response.status_code == 404, (method, path)
        assert response.json()["error"]["code"] == "not_found"
