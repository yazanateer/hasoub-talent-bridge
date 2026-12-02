"""The Public_Origin's edge (infra-baseline 5.2; requirements 6.3, 6.5, 7.7).

* An Internal_Route, a path under ``/internal/``, is refused for a request from outside, in
  every spelling a client could try, with and without a session.
* A request over HTTP is redirected to HTTPS.
* A public route does reach its Service, and says which commit it runs.

These need CloudFront in front, so they run only against an Environment.
"""

from urllib.parse import urlsplit

import httpx
import pytest
from cloudkit import login
from conftest import Target
from harness import PUBLIC_PREFIXES

pytestmark = pytest.mark.cloud

# A real Internal_Route of each Service: were the edge to let it through, the Service would
# answer 401 or 405, not 404.
INTERNAL_ROUTES = {
    "identity": ("GET", "/internal/v1/hl-recipients"),
    "candidate": ("GET", "/internal/matching/profiles"),
    "job": ("GET", "/internal/v1/jobs"),
    "application": ("GET", "/internal/v1/applied-jobs"),
    "ai_matching": ("POST", "/internal/job-events"),
}
# ai-matching's contract with candidate-service is open on its own port and not under
# /internal, so the edge refuses these paths by name (infra-baseline 5.3).
SERVICE_ONLY_ROUTES = [
    ("POST", "/api/ai/parse-jobs"),
    ("GET", "/api/ai/cv-versions/00000000-0000-4000-8000-000000000000/extraction"),
    ("POST", "/api/ai/erasure-requests"),
]
# Ways a client might spell the same path to get past a check on the first segment.
SPELLINGS = [
    "{path}",
    "/{path}",
    "/.{path}",
    "/%69nternal{rest}",
    "/x/..{path}",
    "/x/%2e%2e{path}",
]


def _require_cloud(target: Target) -> None:
    if target.where != "cloud":
        pytest.skip("the edge exists only in an Environment")


def _spellings(path: str) -> list[str]:
    rest = path.removeprefix("/internal")
    return [s.format(path=path, rest=rest) for s in SPELLINGS]


@pytest.mark.parametrize("service", list(INTERNAL_ROUTES))
def test_an_internal_route_is_refused_at_the_edge(target: Target, service: str) -> None:
    _require_cloud(target)
    origin = target.stack.frontend
    method, path = INTERNAL_ROUTES[service]
    admin = login(target.stack.identity, target.admin_email, target.admin_password, "the HL_Admin")
    prefix = PUBLIC_PREFIXES[service]
    with httpx.Client(base_url=origin, timeout=30) as client:
        for headers, who in (({}, "no session"), (admin, "an HL_Admin's session")):
            for spelling in _spellings(path):
                url = f"{prefix}{spelling}"
                response = client.request(method, url, headers=headers)
                assert response.status_code == 404, (
                    f"edge: {method} {url} with {who} returned {response.status_code} "
                    f"({response.text[:100]!r}), local-through-the-edge returns 404 for every "
                    "path under /internal/ (requirement 6.3)"
                )
                assert not response.headers.get("content-type", "").startswith(
                    "application/json"
                ), (
                    f"edge: {method} {url} was answered by the Service with a JSON 404, not "
                    "refused at the edge"
                )


@pytest.mark.parametrize(("method", "url"), SERVICE_ONLY_ROUTES)
def test_a_service_to_service_route_outside_internal_is_refused_at_the_edge(
    target: Target, method: str, url: str
) -> None:
    _require_cloud(target)
    with httpx.Client(base_url=target.stack.frontend, timeout=30) as client:
        response = client.request(method, url)
    assert response.status_code == 404, (
        f"edge: {method} {url} returned {response.status_code} ({response.text[:100]!r}); the "
        "path is service-to-service only and unauthenticated, so it must be refused at the edge"
    )
    assert not response.headers.get("content-type", "").startswith("application/json"), (
        f"edge: {method} {url} was answered by ai-matching-service with a JSON 404, not refused "
        "at the edge"
    )


@pytest.mark.parametrize("service", list(PUBLIC_PREFIXES))
def test_a_public_route_reaches_its_service_and_names_its_commit(
    target: Target, service: str
) -> None:
    _require_cloud(target)
    response = target.stack.clients[service].get("/health/live")
    assert response.status_code == 200, (
        f"edge: GET {PUBLIC_PREFIXES[service]}/health/live returned {response.status_code} "
        f"({response.text[:100]!r}), local returns 200"
    )
    version = response.json().get("version")
    assert isinstance(version, str) and version not in ("", "local", "bootstrap"), (
        f"{service}-service: /health/live reports version {version!r}, an Environment reports the "
        "commit it runs (requirement 7.7)"
    )


def test_http_is_redirected_to_https(target: Target) -> None:
    _require_cloud(target)
    host = urlsplit(target.stack.frontend).netloc
    response = httpx.get(
        f"http://{host}/api/identity/health/live", follow_redirects=False, timeout=30
    )
    assert response.status_code in (301, 302, 307, 308), (
        f"edge: GET http://{host}/... returned {response.status_code}, expected a redirect "
        "to HTTPS (requirement 6.5)"
    )
    location = response.headers.get("location", "")
    assert location.startswith(f"https://{host}"), (
        f"edge: the redirect from http://{host} goes to {location!r}, expected https://{host}/..."
    )
