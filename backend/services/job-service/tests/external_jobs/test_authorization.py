"""Every feed endpoint is HL_Admin-only (external-job-feed 22.1; Requirements 20.1-20.5,
27.7)."""

import uuid

import pytest

from app.main import create_app
from app.services.errors import Forbidden
from app.services.external_companies import ExternalCompanyService
from app.services.ingestion_admin import IngestionRunReadService, ManualIngestionTrigger
from app.services.review_queue import ReviewFilters, ReviewPageRequest, ReviewQueueService
from app.services.session import Session
from tests.conftest import requires_db
from tests.external_jobs.api_harness import ADMIN, CANDIDATE, REFERRER, ApiHarness

X = str(uuid.uuid4())
C = "/admin/external-jobs/companies"
Q = "/admin/external-jobs/review-queue"
R = "/admin/external-jobs/ingestion-runs"

# (method, path, json body) for every feed endpoint.
ENDPOINTS: list[tuple[str, str, dict[str, object] | None]] = [
    ("POST", C, {"display_name": "Acme"}),
    ("GET", C, None),
    ("GET", f"{C}/{X}", None),
    ("PATCH", f"{C}/{X}", {"display_name": "Acme"}),
    ("POST", f"{C}/{X}/sources", {"provider": "greenhouse", "source_identifier": "acme"}),
    ("GET", f"{C}/{X}/sources/{X}", None),
    ("PATCH", f"{C}/{X}/sources/{X}", {"source_identifier": "acme2"}),
    ("DELETE", f"{C}/{X}/sources/{X}", None),
    ("POST", f"{C}/{X}/sources/{X}/approve", {"note": "basis"}),
    ("POST", f"{C}/{X}/sources/{X}/disable", None),
    ("POST", f"{C}/{X}/sources/{X}/enable", None),
    ("GET", R, None),
    ("GET", f"{R}/trigger", None),
    ("GET", f"{R}/{X}", None),
    ("POST", R, {}),
    ("GET", Q, None),
    ("GET", f"{Q}/count", None),
    ("GET", f"{Q}/needs-processing", None),
    ("GET", f"{Q}/{X}", None),
    ("POST", f"{Q}/{X}/approve", {}),
    ("POST", f"{Q}/{X}/reject", {"reason_code": "other"}),
    ("POST", f"{Q}/{X}/retry", None),
]


def _paths() -> dict[str, set[str]]:
    paths = create_app().openapi()["paths"]
    return {path: {m.upper() for m in ops} for path, ops in paths.items()}


def test_the_matrix_covers_every_feed_route() -> None:
    def template(path: str) -> str:
        for name in ("company_id", "source_id", "run_id", "review_item_id"):
            path = path.replace("{" + name + "}", "{id}")
        return path.replace(X, "{id}")

    routes = {
        (method, template(path))
        for path, methods in _paths().items()
        if path.startswith("/admin/external-jobs")
        for method in methods
    }
    assert routes == {(m, template(p)) for m, p, _ in ENDPOINTS}


def test_no_public_or_internal_route_touches_ingestion() -> None:
    for path in _paths():
        if path.startswith("/admin/"):
            continue
        assert "external" not in path and "ingest" not in path, path


@pytest.mark.integration
@requires_db
@pytest.mark.parametrize(("method", "path", "body"), ENDPOINTS)
@pytest.mark.parametrize(
    ("who", "expected"),
    [(CANDIDATE, 403), (REFERRER, 403), (None, 401)],
    ids=["candidate", "referrer", "anonymous"],
)
async def test_non_admins_are_refused(
    api: ApiHarness,
    method: str,
    path: str,
    body: dict[str, object] | None,
    who: Session | None,
    expected: int,
) -> None:
    api.as_(who)
    response = await api.client.request(method, path, json=body)
    assert response.status_code == expected, (method, path, response.text)


@pytest.mark.integration
@requires_db
@pytest.mark.parametrize(("method", "path", "body"), ENDPOINTS)
async def test_admins_pass_the_role_check(
    api: ApiHarness, method: str, path: str, body: dict[str, object] | None
) -> None:
    api.as_(ADMIN)
    response = await api.client.request(method, path, json=body)
    # An unknown id is 404 and the disabled trigger is 404; never 401 or 403.
    assert response.status_code not in (401, 403), (method, path, response.text)
    assert response.status_code < 500


@pytest.mark.integration
@requires_db
@pytest.mark.parametrize("who", [CANDIDATE, REFERRER], ids=["candidate", "referrer"])
async def test_services_recheck_the_role(api: ApiHarness, who: Session) -> None:
    companies = ExternalCompanyService(api.db, app_env="dev", min_interval_hours=20)
    queue = ReviewQueueService(api.db, open_ended_expiry_days=30, max_normalization_attempts=3)
    runs = IngestionRunReadService(api.db)
    trigger = ManualIngestionTrigger(enabled=True, sessions=None, ingestion=None, tasks=set())  # type: ignore[arg-type]
    calls = [
        companies.list_companies(session=who),
        queue.list_queue(session=who, filters=ReviewFilters(), page=ReviewPageRequest()),
        queue.count(session=who),
        queue.needs_processing(session=who),
        queue.read(session=who, review_item_id=uuid.uuid4()),
        runs.list_runs(session=who),
        runs.read_run(session=who, run_id=uuid.uuid4()),
        trigger.start(session=who, source_id=None),
    ]
    for call in calls:
        with pytest.raises(Forbidden):
            await call
