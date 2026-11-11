"""HttpIdentityClient against a stub of identity-service's ``GET /auth/me`` contract."""

import httpx
import pytest

from app.clients.identity import (
    HttpIdentityClient,
    IdentityUnauthenticatedError,
    IdentityUnavailableError,
    UnrecognizedRoleError,
)
from app.services.session import Role, Session

BASE = "http://identity.internal:8001"


def _client(handler: httpx.MockTransport, timeout: float = 1) -> HttpIdentityClient:
    return HttpIdentityClient(base_url=BASE, timeout_seconds=timeout, transport=handler)


@pytest.mark.parametrize(
    ("role", "expected"),
    [
        ("HL_Admin", Role.HL_ADMIN),
        ("Candidate", Role.CANDIDATE),
        ("Referrer", Role.REFERRER),
    ],
)
async def test_resolves_the_account_and_role_with_the_callers_token(
    role: str, expected: Role
) -> None:
    seen: dict[str, object] = {}

    def handle(request: httpx.Request) -> httpx.Response:
        seen["method"] = request.method
        seen["path"] = request.url.path
        seen["authorization"] = request.headers.get("Authorization")
        return httpx.Response(200, json={"id": "acc-1", "role": role, "email": "x@example.com"})

    session = await _client(httpx.MockTransport(handle)).resolve_session("token-abc")

    assert session == Session(account_identifier="acc-1", role=expected)
    assert seen == {"method": "GET", "path": "/auth/me", "authorization": "Bearer token-abc"}


async def test_rejected_credentials_are_unauthenticated() -> None:
    client = _client(httpx.MockTransport(lambda _: httpx.Response(401, json={"detail": "no"})))

    with pytest.raises(IdentityUnauthenticatedError):
        await client.resolve_session("expired")


async def test_role_outside_the_contract_is_unrecognized() -> None:
    client = _client(
        httpx.MockTransport(lambda _: httpx.Response(200, json={"id": "a", "role": "Owner"}))
    )

    with pytest.raises(UnrecognizedRoleError):
        await client.resolve_session("token")


def _timeout(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("timed out", request=request)


def _refused(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("refused", request=request)


@pytest.mark.parametrize(
    "handler",
    [
        _timeout,
        _refused,
        lambda _: httpx.Response(500),
        lambda _: httpx.Response(403),
        lambda _: httpx.Response(200, text="not json"),
        lambda _: httpx.Response(200, json={"id": "a"}),
    ],
)
async def test_faults_are_unavailable(handler: object) -> None:
    client = _client(httpx.MockTransport(handler))  # type: ignore[arg-type]

    with pytest.raises(IdentityUnavailableError):
        await client.resolve_session("token")


@pytest.mark.parametrize(
    "handler",
    [
        _timeout,
        _refused,
        lambda _: httpx.Response(500),
        lambda _: httpx.Response(401),
        lambda _: httpx.Response(200, text="not json"),
        lambda _: httpx.Response(200, json={"id": "a", "role": "Owner"}),
    ],
)
async def test_no_error_string_contains_the_internal_address(handler: object) -> None:
    client = _client(httpx.MockTransport(handler))  # type: ignore[arg-type]

    with pytest.raises(
        (IdentityUnavailableError, IdentityUnauthenticatedError, UnrecognizedRoleError)
    ) as exc_info:
        await client.resolve_session("token")

    message = str(exc_info.value)
    assert "identity.internal" not in message and "8001" not in message
    assert "http" not in message


async def test_configured_timeout_is_used() -> None:
    client = _client(httpx.MockTransport(lambda _: httpx.Response(200)), timeout=7.5)

    assert client._http.timeout == httpx.Timeout(7.5)
