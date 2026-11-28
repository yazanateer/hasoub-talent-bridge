"""Authentication and authorization dependencies, with no database: every case
here is rejected before a handler runs (11.7, 12.1-12.7, 12.10, 13.8, NFR 2.1)."""

import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.api.deps import (
    get_application_service,
    get_applied_jobs_service,
    get_dashboard_service,
    get_referral_count_service,
)
from app.clients.identity import (
    IdentityUnauthenticatedError,
    IdentityUnavailableError,
    UnrecognizedRoleError,
)
from app.main import create_app
from app.services.session import Role
from tests.fakes import FakeIdentityClient

APP_ID = uuid.uuid4()
PUBLIC_ROUTES: list[tuple[str, str, dict[str, Any] | None, Role]] = [
    ("POST", "/candidate/applications", {"job_id": str(uuid.uuid4())}, Role.CANDIDATE),
    ("GET", "/candidate/applications", None, Role.CANDIDATE),
    ("GET", f"/candidate/applications/by-job/{uuid.uuid4()}", None, Role.CANDIDATE),
    ("GET", f"/candidate/applications/{APP_ID}", None, Role.CANDIDATE),
    ("POST", f"/candidate/applications/{APP_ID}/status", {"status": "Submitted"}, Role.CANDIDATE),
    ("GET", f"/candidate/applications/{APP_ID}/history", None, Role.CANDIDATE),
    ("GET", "/admin/applications", None, Role.HL_ADMIN),
    ("GET", f"/admin/applications/{APP_ID}", None, Role.HL_ADMIN),
    ("POST", f"/admin/applications/{APP_ID}/override", {"status": "Hired"}, Role.HL_ADMIN),
]
# Each internal route with the name of its id-list field.
INTERNAL_ROUTES = [
    ("/internal/v1/referral-counts", "job_ids"),
    ("/internal/v1/applied-jobs", "account_ids"),
    ("/internal/v1/job-application-counts", "job_ids"),
    ("/internal/v1/candidate-activity", "account_ids"),
]


class _Untouchable:
    """Stands in for a service: any use means a request got past the guards."""

    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"the service was reached ({name})")


class Harness:
    def __init__(self, app: FastAPI, client: AsyncClient, identity: FakeIdentityClient) -> None:
        self.app = app
        self.client = client
        self.identity = identity

    def token(self, role: Role) -> dict[str, str]:
        token, _ = self.identity.sign_in(role)
        return {"Authorization": f"Bearer {token}"}

    def failing(self, error: Exception) -> dict[str, str]:
        self.identity.sessions["bad"] = error
        return {"Authorization": "Bearer bad"}


@pytest.fixture
async def harness() -> AsyncIterator[Harness]:
    app = create_app()
    identity = FakeIdentityClient()
    app.state.identity_client = identity
    app.dependency_overrides[get_application_service] = _Untouchable
    app.dependency_overrides[get_referral_count_service] = _Untouchable
    app.dependency_overrides[get_applied_jobs_service] = _Untouchable
    app.dependency_overrides[get_dashboard_service] = _Untouchable
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield Harness(app, client, identity)


def _assert_error(response: Any, status: int, code: str) -> None:
    assert response.status_code == status, response.text
    body = response.json()
    assert body["error"]["code"] == code
    assert "current_status" not in body["error"]
    assert "localhost" not in response.text and "internal-key" not in response.text


@pytest.mark.parametrize(("method", "path", "body", "_role"), PUBLIC_ROUTES)
async def test_no_token_is_401(
    harness: Harness, method: str, path: str, body: dict[str, Any] | None, _role: Role
) -> None:
    response = await harness.client.request(method, path, json=body)
    _assert_error(response, 401, "unauthenticated")
    assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize(("method", "path", "body", "_role"), PUBLIC_ROUTES)
async def test_invalid_expired_or_disabled_session_is_401(
    harness: Harness, method: str, path: str, body: dict[str, Any] | None, _role: Role
) -> None:
    # identity answers 401 for an invalid or expired token and for a Disabled account.
    for headers in (
        {"Authorization": "Bearer unknown-token"},
        harness.failing(IdentityUnauthenticatedError("disabled")),
    ):
        response = await harness.client.request(method, path, json=body, headers=headers)
        _assert_error(response, 401, "unauthenticated")


@pytest.mark.parametrize(("method", "path", "body", "_role"), PUBLIC_ROUTES)
async def test_unrecognized_role_is_403(
    harness: Harness, method: str, path: str, body: dict[str, Any] | None, _role: Role
) -> None:
    headers = harness.failing(UnrecognizedRoleError("unknown role"))
    response = await harness.client.request(method, path, json=body, headers=headers)
    _assert_error(response, 403, "forbidden")


@pytest.mark.parametrize(("method", "path", "body", "_role"), PUBLIC_ROUTES)
async def test_identity_down_is_503(
    harness: Harness, method: str, path: str, body: dict[str, Any] | None, _role: Role
) -> None:
    headers = harness.failing(IdentityUnavailableError("down"))
    response = await harness.client.request(method, path, json=body, headers=headers)
    _assert_error(response, 503, "dependency_unavailable")


@pytest.mark.parametrize(("method", "path", "body", "allowed"), PUBLIC_ROUTES)
async def test_wrong_role_is_403_including_referrer(
    harness: Harness, method: str, path: str, body: dict[str, Any] | None, allowed: Role
) -> None:
    for role in Role:
        if role is allowed:
            continue
        response = await harness.client.request(
            method, path, json=body, headers=harness.token(role)
        )
        _assert_error(response, 403, "forbidden")


async def test_authentication_is_checked_before_the_body(harness: Harness) -> None:
    response = await harness.client.post("/candidate/applications", json={"nonsense": True})
    _assert_error(response, 401, "unauthenticated")


@pytest.mark.parametrize(("path", "field"), INTERNAL_ROUTES)
@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"X-Internal-Api-Key": ""},
        {"X-Internal-Api-Key": "wrong"},
        {"X-Internal-Api-Key": "local-dev-application-internal-key "},
        {"X-Internal-Key": "local-dev-application-internal-key"},
    ],
)
async def test_internal_route_rejects_a_missing_or_wrong_key_before_any_lookup(
    harness: Harness, headers: dict[str, str], path: str, field: str
) -> None:
    response = await harness.client.post(path, json={field: [str(uuid.uuid4())]}, headers=headers)
    _assert_error(response, 401, "unauthenticated")


@pytest.mark.parametrize(("path", "field"), INTERNAL_ROUTES)
async def test_internal_route_does_not_accept_a_user_session(
    harness: Harness, path: str, field: str
) -> None:
    for role in Role:
        response = await harness.client.post(
            path, json={field: [str(uuid.uuid4())]}, headers=harness.token(role)
        )
        _assert_error(response, 401, "unauthenticated")


@pytest.mark.parametrize(("path", "field"), INTERNAL_ROUTES)
async def test_internal_key_is_checked_before_validation(
    harness: Harness, path: str, field: str
) -> None:
    response = await harness.client.post(path, json={field: []})
    _assert_error(response, 401, "unauthenticated")
