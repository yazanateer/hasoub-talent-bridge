"""The skill-gap-insights routes end to end: HTTP, the real services, one database.

Skill-gap-insights task 4.2. The services are built by the application's own
wiring from peers whose model and notes client are spies, so a route that reached
for either would be counted (6.1, 6.5). Only the peers are fakes.
"""

import dataclasses
from collections.abc import AsyncIterator
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_community_stats, get_course_link_service, get_skill_insight_service
from app.clients.notes import NotesRead
from app.main import create_app
from app.models import CourseLink, CourseLinkEvent
from app.schemas.matching import is_self_safe
from app.services.invocations import LoggedModelClient
from app.wiring import MatchingPeers, community_stats, course_links, skill_insights
from tests.conftest import requires_db
from tests.fakes import FakeIdentity
from tests.services.test_matching_service import CountingModel, _NullSink
from tests.worker.matching_env import WorkerEnv

pytestmark = [pytest.mark.integration, requires_db]

CANDIDATE = {"Authorization": "Bearer candidate-token"}  # account "acc-candidate"
ADMIN = {"Authorization": "Bearer admin-token"}  # account "acc-admin"
REFERRER = {"Authorization": "Bearer referrer-token"}
JOB = {"required_skills": ["go", "sql"], "nice_to_have_skills": ["java"]}
URL = "https://hasoub.example.org/courses/go"


class SpyNotes:
    """A notes client that counts every read; no insights route may make one."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.calls = 0

    async def ai_usable_notes(self, record_id: str) -> NotesRead:
        self.calls += 1
        result: NotesRead = await self._inner.ai_usable_notes(record_id)
        return result


class Api:
    def __init__(self, env: WorkerEnv, client: AsyncClient, model: CountingModel, notes: SpyNotes):
        self.env = env
        self.client = client
        self.model = model
        self.notes = notes

    async def call(self, method: str, path: str, headers: dict[str, str], json: Any = None) -> Any:
        return await self.client.request(method, path, headers=headers, json=json)

    async def own(self) -> dict[str, Any]:
        response = await self.call("GET", "/insights/me", CANDIDATE)
        assert response.status_code == 200, response.text
        payload: dict[str, Any] = response.json()
        assert is_self_safe(payload)
        return payload

    async def links_of(self, skill: str) -> list[dict[str, Any]]:
        payload = await self.own()
        [gap] = [gap for gap in payload["skills"] if gap["skill"] == skill]
        links: list[dict[str, Any]] = gap["course_links"]
        return links

    async def history(self) -> list[tuple[str, str, str]]:
        rows = await self.env.db.scalars(
            select(CourseLinkEvent).order_by(CourseLinkEvent.created_at, CourseLinkEvent.id)
        )
        return [(row.action, row.title, row.actor_account_identifier) for row in rows.all()]


@pytest.fixture
async def api(db_session: AsyncSession) -> AsyncIterator[Api]:
    env = WorkerEnv(db_session)
    app = create_app()
    app.state.identity_client = FakeIdentity()
    model = CountingModel()
    notes = SpyNotes(env.world.notes)
    real: MatchingPeers = app.state.matching
    peers = dataclasses.replace(real, model=LoggedModelClient(model, _NullSink()), notes=notes)
    overrides = app.dependency_overrides
    overrides[get_skill_insight_service] = lambda: skill_insights(db_session, peers)
    overrides[get_community_stats] = lambda: community_stats(db_session, peers)
    overrides[get_course_link_service] = lambda: course_links(db_session)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield Api(env, client, model, notes)


async def _scored(api: Api) -> tuple[str, str]:
    """The signed-in Candidate, scored against one Open_Job, and a refreshed community."""
    env = api.env
    record_id = await env.candidate(account="acc-candidate", key_skills=["Python"])
    job_id = await env.job(**JOB)
    await env.score_all()  # also runs the refresh the worker schedules
    return record_id, job_id


# --- course links end to end (5.1, 5.2, 5.4, 5.5) ------------------------------------


async def test_course_links_are_created_shown_changed_and_removed_over_http(api: Api) -> None:
    await _scored(api)
    assert await api.links_of("go") == []

    created = await api.call(
        "POST",
        "/admin/insights/course-links",
        ADMIN,
        {"skill": "Go", "title": "Go for backend developers", "url": URL},
    )
    assert created.status_code == 201, created.text
    link = created.json()
    assert (link["skill"], link["title"], link["url"]) == ("go", "Go for backend developers", URL)

    listed = await api.call("GET", "/admin/insights/course-links", ADMIN)
    assert [row["id"] for row in listed.json()] == [link["id"]]
    # The Candidate sees it next to the skill it belongs to, and nowhere else.
    assert await api.links_of("go") == [link]
    assert await api.links_of("java") == []

    changed = await api.call(
        "PUT",
        f"/admin/insights/course-links/{link['id']}",
        ADMIN,
        {"title": "Go, second edition", "url": URL + "/v2"},
    )
    assert changed.status_code == 200
    assert [row["title"] for row in await api.links_of("go")] == ["Go, second edition"]

    removed = await api.call("DELETE", f"/admin/insights/course-links/{link['id']}", ADMIN)
    assert removed.status_code == 204
    assert await api.links_of("go") == []
    assert (await api.call("GET", "/admin/insights/course-links", ADMIN)).json() == []

    # Every change is recorded with its actor (5.5).
    assert await api.history() == [
        ("created", "Go for backend developers", "acc-admin"),
        ("updated", "Go, second edition", "acc-admin"),
        ("removed", "Go, second edition", "acc-admin"),
    ]


async def test_course_link_refusals_change_nothing(api: Api) -> None:
    await _scored(api)
    attempts = [
        ({"skill": "go", "title": "Go", "url": "http://insecure.example.org"}, 422),
        ({"skill": "rust", "title": "Rust", "url": URL}, 422),
        ({"skill": "go", "title": " ", "url": URL}, 422),
    ]
    for body, status in attempts:
        response = await api.call("POST", "/admin/insights/course-links", ADMIN, body)
        assert response.status_code == status, response.text

    for title in ("A", "B", "C"):
        response = await api.call(
            "POST",
            "/admin/insights/course-links",
            ADMIN,
            {"skill": "go", "title": title, "url": URL},
        )
        assert response.status_code == 201
    fourth = await api.call(
        "POST", "/admin/insights/course-links", ADMIN, {"skill": "go", "title": "D", "url": URL}
    )

    assert fourth.status_code == 409
    assert fourth.json()["error"]["detail"] == {"limit": 3}
    assert [title for _, title, _ in await api.history()] == ["A", "B", "C"]


@pytest.mark.parametrize("headers", [CANDIDATE, REFERRER], ids=["candidate", "referrer"])
async def test_other_roles_change_no_course_link_and_read_no_community_data(
    api: Api, headers: dict[str, str]
) -> None:
    await _scored(api)
    created = await api.call(
        "POST", "/admin/insights/course-links", ADMIN, {"skill": "go", "title": "Go", "url": URL}
    )
    link_id = created.json()["id"]

    refused = [
        await api.call(
            "POST",
            "/admin/insights/course-links",
            headers,
            {"skill": "sql", "title": "SQL", "url": URL},
        ),
        await api.call(
            "PUT", f"/admin/insights/course-links/{link_id}", headers, {"title": "X", "url": URL}
        ),
        await api.call("DELETE", f"/admin/insights/course-links/{link_id}", headers),
        await api.call("GET", "/admin/insights/course-links", headers),
        await api.call("GET", "/admin/insights/skills", headers),
        await api.call("GET", "/admin/insights/skills/go/jobs", headers),
    ]

    for response in refused:
        assert response.status_code == 403
        assert set(response.json()) == {"error"}
        assert "go" not in response.text and "job-" not in response.text
    assert await api.env.db.scalar(select(func.count()).select_from(CourseLink)) == 1
    assert [action for action, _, _ in await api.history()] == ["created"]


# --- Community_Insights over HTTP (4.1, 4.3, 4.5, 4.7) --------------------------------


async def test_community_insights_over_http_name_no_candidate(api: Api) -> None:
    record_id, job_id = await _scored(api)

    response = await api.call("GET", "/admin/insights/skills", ADMIN)

    assert response.status_code == 200
    payload = response.json()
    assert (payload["open_jobs"], payload["eligible_candidates"]) == (1, 1)
    assert {skill["skill"] for skill in payload["skills"]} == {"go", "sql", "java"}
    assert record_id not in response.text and "acc-candidate" not in response.text
    # One Candidate is below the default threshold of 5: hidden, never 1 (4.4).
    go = next(skill for skill in payload["skills"] if skill["skill"] == "go")
    assert go["candidates_required_gap"] == {"value": None, "below_threshold": True}
    jobs = await api.call("GET", "/admin/insights/skills/go/jobs", ADMIN)
    assert [job["job_id"] for job in jobs.json()] == [job_id]


# --- no model, no notes (6.1, 6.5) -----------------------------------------------------


async def test_no_insights_route_calls_the_model_or_reads_notes(api: Api) -> None:
    await _scored(api)
    worker_calls = api.env.model.calls
    created = await api.call(
        "POST", "/admin/insights/course-links", ADMIN, {"skill": "go", "title": "Go", "url": URL}
    )
    link_id = created.json()["id"]

    for language in ("en", "ar", "he"):
        assert (
            await api.call("GET", f"/insights/me?lang={language}", CANDIDATE)
        ).status_code == 200
        assert (
            await api.call("GET", f"/admin/insights/skills?lang={language}", ADMIN)
        ).status_code == 200
    calls = [
        ("GET", "/admin/insights/skills/go/jobs", None, 200),
        ("GET", "/admin/insights/course-links", None, 200),
        ("PUT", f"/admin/insights/course-links/{link_id}", {"title": "Go 2", "url": URL}, 200),
        ("DELETE", f"/admin/insights/course-links/{link_id}", None, 204),
    ]
    for method, path, body, status in calls:
        assert (await api.call(method, path, ADMIN, body)).status_code == status

    assert api.model.calls == 0
    assert api.notes.calls == 0
    assert api.env.model.calls == worker_calls
