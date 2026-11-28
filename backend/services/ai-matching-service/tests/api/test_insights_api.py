"""The skill-gap-insights routes over the real app with fake services (no database).

What these pin is the HTTP contract (skill-gap-insights task 4.2): who may call
what (401 before 403, and a refused caller gets no data), the shapes each role
receives, the error envelopes of the course link routes, and that the insights
code imports no notes client and no model client (6.1, 6.5). The services are
tested against a real database elsewhere; here they are replaced through the
dependencies.
"""

import ast
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_community_stats, get_course_link_service, get_skill_insight_service
from app.core.config import get_settings
from app.main import create_app
from app.models import CourseLink
from app.models.matching_enums import Band
from app.schemas.insights import SkillInsightsSelf
from app.schemas.matching import is_self_safe, self_checked
from app.services.errors import (
    InvalidCourseTitle,
    InvalidCourseUrl,
    NotFound,
    ServiceError,
    TooManyCourseLinks,
    UnknownSkill,
)
from app.services.insights.candidate import (
    JobLift,
    NotApproved,
    SkillGapView,
    SkillInsightsView,
)
from app.services.insights.community import (
    CommunityCount,
    CommunityInsightsView,
    CommunitySkillView,
)
from app.services.matching import JobSummary, NotConfirmed
from app.services.session import Session
from tests.fakes import FakeIdentity

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
LINK_ID = uuid.UUID("00000000-0000-4000-8000-000000000001")
JOB = JobSummary(
    job_id="job-1",
    title="Backend Engineer",
    company_name="Acme (invented)",
    location="Haifa",
    remote="hybrid",
    status="Open",
)
LINK = CourseLink(
    id=LINK_ID,
    skill="go",
    title="Go for backend developers",
    url="https://hasoub.example.org/courses/go",
    created_at=NOW,
    updated_at=NOW,
    actor_account_identifier="acc-admin",
)
VIEW = SkillInsightsView(
    skills=[
        SkillGapView(
            skill="go",
            label="Go",
            required_jobs=1,
            nice_to_have_jobs=0,
            band_lift=1,
            jobs=[
                JobLift(
                    job=JOB,
                    severity="required",
                    score=61,
                    band=Band.POSSIBLE_FIT,
                    band_if_shown=Band.RECOMMENDED,
                )
            ],
            course_links=[LINK],
        )
    ],
    open_jobs=1,
    computed_at=NOW,
    updating=False,
)
COMMUNITY = CommunityInsightsView(
    skills=[
        CommunitySkillView(
            skill="go",
            label="Go",
            jobs_required=3,
            jobs_nice_to_have=1,
            candidates_required_gap=CommunityCount(value=12),
            candidates_any_gap=CommunityCount(value=None, below_threshold=True),
            candidates_have=CommunityCount(value=0),
        )
    ],
    open_jobs=4,
    eligible_candidates=40,
    computed_at=NOW,
    updating=True,
    small_group_threshold=5,
)
URL = "https://hasoub.example.org/courses/go"


# --- fake services -----------------------------------------------------------------


@dataclass
class FakeInsights:
    result: Any = VIEW
    calls: list[tuple[str, str]] = field(default_factory=list)

    async def for_self(self, *, session: Session, language: str = "en") -> Any:
        self.calls.append((session.account_identifier, language))
        return self.result


@dataclass
class FakeStats:
    calls: list[tuple[str, Any]] = field(default_factory=list)

    async def read(self, *, session: Session, language: str = "en") -> CommunityInsightsView:
        self.calls.append(("read", language))
        return COMMUNITY

    async def jobs_for_skill(self, *, session: Session, skill: str) -> list[JobSummary]:
        self.calls.append(("jobs", skill))
        return [JOB]


@dataclass
class FakeLinks:
    raises: ServiceError | None = None
    calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)

    def _record(self, name: str, **kwargs: Any) -> None:
        self.calls.append((name, kwargs))
        if self.raises is not None:
            raise self.raises

    async def list_all(self, *, session: Session) -> list[CourseLink]:
        self._record("list")
        return [LINK]

    async def create(self, *, session: Session, skill: str, title: str, url: str) -> CourseLink:
        self._record("create", skill=skill, title=title, url=url)
        return LINK

    async def update(
        self, *, session: Session, link_id: uuid.UUID, title: str, url: str
    ) -> CourseLink:
        self._record("update", link_id=link_id, title=title, url=url)
        return LINK

    async def remove(self, *, session: Session, link_id: uuid.UUID) -> None:
        self._record("remove", link_id=link_id)


class Harness:
    def __init__(self, app: FastAPI, client: AsyncClient) -> None:
        self.app = app
        self.client = client
        self.insights = FakeInsights()
        self.stats = FakeStats()
        self.links = FakeLinks()
        overrides = app.dependency_overrides
        overrides[get_skill_insight_service] = lambda: self.insights
        overrides[get_community_stats] = lambda: self.stats
        overrides[get_course_link_service] = lambda: self.links

    @property
    def untouched(self) -> bool:
        return not (self.insights.calls or self.stats.calls or self.links.calls)


@pytest.fixture
async def harness(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Harness]:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy")
    get_settings.cache_clear()
    app = create_app()
    app.state.identity_client = FakeIdentity()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield Harness(app, client)
    # The Settings built above stay cached, as after the import in conftest.


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


CANDIDATE = _auth("candidate-token")
ADMIN = _auth("admin-token")
CANDIDATE_ROUTES: list[tuple[str, str, Any]] = [("GET", "/insights/me", None)]
ADMIN_ROUTES: list[tuple[str, str, Any]] = [
    ("GET", "/admin/insights/skills", None),
    ("GET", "/admin/insights/skills/go/jobs", None),
    ("GET", "/admin/insights/course-links", None),
    ("POST", "/admin/insights/course-links", {"skill": "go", "title": "Go", "url": URL}),
    ("PUT", f"/admin/insights/course-links/{LINK_ID}", {"title": "Go", "url": URL}),
    ("DELETE", f"/admin/insights/course-links/{LINK_ID}", None),
]


# --- who may call what (4.6, 5.6, 1.8) ---------------------------------------------


@pytest.mark.parametrize(("method", "path", "body"), CANDIDATE_ROUTES + ADMIN_ROUTES)
async def test_no_or_bad_credentials_are_401_and_run_nothing(
    harness: Harness, method: str, path: str, body: Any
) -> None:
    for headers in ({}, _auth("not-a-token")):
        response = await harness.client.request(method, path, json=body, headers=headers)
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "unauthenticated"
    assert harness.untouched


async def test_every_insights_route_is_listed_and_demands_credentials(harness: Harness) -> None:
    """A route added later without a guard, or left out of these lists, fails here."""
    schema = harness.app.openapi()["paths"]
    routes = {
        (method.upper(), path)
        for path, operations in schema.items()
        for method, operation in operations.items()
        if "insights" in operation.get("tags", [])
    }
    assert routes == {
        ("GET", "/insights/me"),
        ("GET", "/admin/insights/skills"),
        ("GET", "/admin/insights/skills/{skill}/jobs"),
        ("GET", "/admin/insights/course-links"),
        ("POST", "/admin/insights/course-links"),
        ("PUT", "/admin/insights/course-links/{link_id}"),
        ("DELETE", "/admin/insights/course-links/{link_id}"),
    }
    for method, path in routes:
        concrete = path.replace("{skill}", "go").replace("{link_id}", str(LINK_ID))
        response = await harness.client.request(method, concrete, json={})
        assert response.status_code == 401, (method, path)
    assert harness.untouched


@pytest.mark.parametrize(("method", "path", "body"), ADMIN_ROUTES)
@pytest.mark.parametrize("token", ["candidate-token", "referrer-token"])
async def test_admin_routes_refuse_every_other_role_with_no_data(
    harness: Harness, method: str, path: str, body: Any, token: str
) -> None:
    response = await harness.client.request(method, path, json=body, headers=_auth(token))

    assert response.status_code == 403
    # The error envelope and nothing else: no count, skill, job or link (4.6).
    assert response.json() == {
        "error": {"code": "forbidden", "message": "You are not allowed to perform this action."}
    }
    assert harness.untouched


@pytest.mark.parametrize("token", ["admin-token", "referrer-token"])
async def test_own_insights_refuse_every_other_role(harness: Harness, token: str) -> None:
    response = await harness.client.get("/insights/me", headers=_auth(token))

    assert response.status_code == 403 and harness.untouched


async def test_an_unreachable_identity_service_is_503(harness: Harness) -> None:
    assert isinstance(harness.app.state.identity_client, FakeIdentity)
    harness.app.state.identity_client.available = False

    response = await harness.client.get("/admin/insights/skills", headers=ADMIN)

    assert response.status_code == 503 and harness.untouched


# --- the Candidate's own insights (1.5 to 1.8, 6.6) ---------------------------------


async def test_own_insights_carry_the_candidates_own_data_only(harness: Harness) -> None:
    response = await harness.client.get("/insights/me?lang=ar", headers=CANDIDATE)

    assert response.status_code == 200
    payload = response.json()
    assert is_self_safe(payload)
    assert set(payload) == {"status", "skills", "open_jobs", "computed_at", "updating"}
    [gap] = payload["skills"]
    assert set(gap) == {
        "skill",
        "label",
        "required_jobs",
        "nice_to_have_jobs",
        "band_lift",
        "jobs",
        "course_links",
    }
    assert set(gap["jobs"][0]) == {"job", "severity", "score", "band", "band_if_shown"}
    assert gap["jobs"][0]["band_if_shown"] == "Recommended"
    assert gap["course_links"] == [
        {"id": str(LINK_ID), "skill": "go", "title": LINK.title, "url": LINK.url}
    ]
    # The caller comes from the session; the language from the request.
    assert harness.insights.calls == [("acc-candidate", "ar")]


async def test_own_insights_pass_through_the_self_check(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The shape cannot hold a forbidden key today; the check guards tomorrow's (6.6)."""
    checked: list[SkillInsightsSelf] = []

    def spy(payload: Any) -> Any:
        checked.append(payload)
        return self_checked(payload)

    monkeypatch.setattr("app.api.insights.self_checked", spy)

    response = await harness.client.get("/insights/me", headers=CANDIDATE)

    assert response.status_code == 200
    assert len(checked) == 1 and checked[0].model_dump(mode="json") == response.json()


@pytest.mark.parametrize(
    ("result", "status"),
    [(NotConfirmed(), "cv_not_confirmed"), (NotApproved(), "not_approved")],
)
async def test_own_insights_without_a_confirmed_cv_or_approval(
    harness: Harness, result: Any, status: str
) -> None:
    harness.insights.result = result

    response = await harness.client.get("/insights/me", headers=CANDIDATE)

    assert response.status_code == 200
    assert response.json() == {"status": status}


# --- Community_Insights (4.1, 4.3, 4.4, 4.5, 4.7) ------------------------------------


async def test_community_insights_carry_counts_only(harness: Harness) -> None:
    response = await harness.client.get("/admin/insights/skills?lang=he", headers=ADMIN)

    assert response.status_code == 200
    payload = response.json()
    assert set(payload) == {
        "skills",
        "open_jobs",
        "eligible_candidates",
        "computed_at",
        "updating",
        "small_group_threshold",
    }
    [go] = payload["skills"]
    assert go["candidates_any_gap"] == {"value": None, "below_threshold": True}
    assert go["candidates_required_gap"] == {"value": 12, "below_threshold": False}
    assert (payload["open_jobs"], payload["eligible_candidates"]) == (4, 40)
    assert harness.stats.calls == [("read", "he")]


@pytest.mark.parametrize(
    ("path", "skill"),
    [
        ("/admin/insights/skills/go/jobs", "go"),
        ("/admin/insights/skills/ci/cd/jobs", "ci/cd"),
        ("/admin/insights/skills/c%23/jobs", "c#"),
        ("/admin/insights/skills/machine%20learning/jobs", "machine learning"),
    ],
)
async def test_jobs_for_a_skill_take_any_token_in_the_path(
    harness: Harness, path: str, skill: str
) -> None:
    response = await harness.client.get(path, headers=ADMIN)

    assert response.status_code == 200
    assert [job["job_id"] for job in response.json()] == ["job-1"]
    assert harness.stats.calls == [("jobs", skill)]


# --- course links (5.1, 5.2, 5.3) ----------------------------------------------------


async def test_course_link_routes_pass_the_request_to_the_service(harness: Harness) -> None:
    client = harness.client
    created = await client.post(
        "/admin/insights/course-links",
        json={"skill": "go", "title": "Go", "url": URL},
        headers=ADMIN,
    )
    listed = await client.get("/admin/insights/course-links", headers=ADMIN)
    updated = await client.put(
        f"/admin/insights/course-links/{LINK_ID}",
        json={"title": "Go 2", "url": URL},
        headers=ADMIN,
    )
    removed = await client.delete(f"/admin/insights/course-links/{LINK_ID}", headers=ADMIN)

    assert created.status_code == 201 and created.json()["id"] == str(LINK_ID)
    assert listed.status_code == 200 and [link["id"] for link in listed.json()] == [str(LINK_ID)]
    assert updated.status_code == 200
    assert removed.status_code == 204 and removed.content == b""
    assert [name for name, _ in harness.links.calls] == ["create", "list", "update", "remove"]
    assert harness.links.calls[0][1] == {"skill": "go", "title": "Go", "url": URL}
    assert harness.links.calls[2][1] == {"link_id": LINK_ID, "title": "Go 2", "url": URL}


@pytest.mark.parametrize(
    ("error", "status", "body"),
    [
        (
            InvalidCourseUrl("not_https", "The course address must start with https://."),
            422,
            {
                "code": "invalid_course_url",
                "message": "The course address must start with https://.",
                "field": "url",
                "detail": {"reason": "not_https"},
            },
        ),
        (
            UnknownSkill(),
            422,
            {
                "code": "unknown_skill",
                "message": "This skill is not known to the platform or to any open job.",
                "field": "skill",
            },
        ),
        (
            InvalidCourseTitle(),
            422,
            {
                "code": "validation_error",
                "message": "The course title must be 1 to 120 characters.",
                "field": "title",
            },
        ),
        (
            TooManyCourseLinks(limit=3),
            409,
            {
                "code": "too_many_course_links",
                "message": "This skill already has the most course links allowed.",
                "detail": {"limit": 3},
            },
        ),
    ],
)
async def test_course_link_refusals_use_the_error_envelope(
    harness: Harness, error: ServiceError, status: int, body: dict[str, Any]
) -> None:
    harness.links.raises = error

    response = await harness.client.post(
        "/admin/insights/course-links",
        json={"skill": "go", "title": "Go", "url": URL},
        headers=ADMIN,
    )

    assert response.status_code == status
    assert response.json() == {"error": body}


@pytest.mark.parametrize(
    ("method", "body"), [("PUT", {"title": "Go", "url": URL}), ("DELETE", None)]
)
async def test_a_missing_link_is_404(harness: Harness, method: str, body: Any) -> None:
    harness.links.raises = NotFound()

    response = await harness.client.request(
        method, f"/admin/insights/course-links/{LINK_ID}", json=body, headers=ADMIN
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


@pytest.mark.parametrize(
    ("method", "path", "body", "field_name"),
    [
        ("POST", "/admin/insights/course-links", {"skill": "go", "url": URL}, "title"),
        ("POST", "/admin/insights/course-links", {"title": "Go", "url": URL}, "skill"),
        ("PUT", "/admin/insights/course-links/not-a-uuid", {"title": "Go", "url": URL}, "link_id"),
        ("PUT", f"/admin/insights/course-links/{LINK_ID}", {"title": "Go"}, "url"),
    ],
)
async def test_a_malformed_request_is_422_in_the_envelope_and_runs_nothing(
    harness: Harness, method: str, path: str, body: Any, field_name: str
) -> None:
    response = await harness.client.request(method, path, json=body, headers=ADMIN)

    assert response.status_code == 422
    error = response.json()["error"]
    assert (error["code"], error["field"]) == ("validation_error", field_name)
    assert harness.untouched


# --- no model, no notes (6.1, 6.5) ---------------------------------------------------

_APP = Path(__file__).resolve().parents[2] / "app"
_INSIGHTS_CODE = sorted((_APP / "services" / "insights").glob("*.py")) + [
    _APP / "api" / "insights.py"
]
# The language names are constants of the model module; nothing that calls a model.
_MODEL_CONSTANTS = {"DEFAULT_LANGUAGE", "LANGUAGES", "Lang"}


def _imports(path: Path) -> list[tuple[str, set[str]]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: list[tuple[str, set[str]]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.extend((alias.name, set()) for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.append((node.module, {alias.name for alias in node.names}))
    return found


def test_the_insights_code_is_where_these_checks_look() -> None:
    names = {path.name for path in _INSIGHTS_CODE}
    assert {"band_lift.py", "candidate.py", "community.py", "course_links.py"} <= names
    assert "insights.py" in names


@pytest.mark.parametrize("path", _INSIGHTS_CODE, ids=lambda path: path.name)
def test_the_insights_code_imports_no_notes_and_no_model_client(path: Path) -> None:
    for module, names in _imports(path):
        assert not module.startswith("app.clients.notes"), (path.name, module)
        assert module != "app.clients" or "notes" not in names, path.name
        assert not module.startswith("app.services.invocations"), (path.name, module)
        if module == "app.services.model_client":
            assert names <= _MODEL_CONSTANTS, (path.name, names)
