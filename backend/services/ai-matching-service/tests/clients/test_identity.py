"""HttpIdentityClient against a stub of identity-service's ``GET /auth/me`` contract."""

from typing import Any

import httpx
import pytest

from app.clients.identity import (
    Contact,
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


# --- job-alerts 3.1: the internal contact read (NFR 2.2) ----------------------------

KEY = "test-identity-key"


def _contact_client(handler: Any, key: str | None = KEY) -> HttpIdentityClient:
    return HttpIdentityClient(
        base_url=BASE,
        timeout_seconds=1,
        internal_api_key=key,
        transport=httpx.MockTransport(handler),
    )


async def test_reads_the_contact_with_the_internal_key() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"email": "dana@example.org", "preferred_locale": "ar"})

    contact = await _contact_client(handle).get_contact("acc-1")

    assert contact == Contact(email="dana@example.org", locale="ar")
    [request] = seen
    assert (request.method, request.url.path) == ("GET", "/internal/accounts/acc-1/contact")
    assert request.headers["X-Internal-Api-Key"] == KEY
    assert "Authorization" not in request.headers


async def test_a_missing_locale_is_english() -> None:
    client = _contact_client(lambda _: httpx.Response(200, json={"email": "d@example.org"}))
    assert await client.get_contact("acc-1") == Contact(email="d@example.org", locale="en")


async def test_an_unknown_or_inactive_account_is_none() -> None:
    client = _contact_client(lambda _: httpx.Response(404, json={"error": {"code": "not_found"}}))
    assert await client.get_contact("acc-1") is None


async def test_the_account_is_one_path_segment() -> None:
    seen: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.raw_path.decode())
        return httpx.Response(404)

    await _contact_client(handle).get_contact("a/../b?c")
    assert seen == ["/internal/accounts/a%2F..%2Fb%3Fc/contact"]


def _no_address(exc: pytest.ExceptionInfo[IdentityUnavailableError]) -> None:
    text = str(exc.value) + repr(exc.value)
    assert "identity.internal" not in text and "8001" not in text and "/internal" not in text


@pytest.mark.parametrize("status", [401, 403, 422, 500, 502, 503])
async def test_any_other_status_is_unavailable_for_contacts(status: int) -> None:
    client = _contact_client(lambda _: httpx.Response(status, json={}))
    with pytest.raises(IdentityUnavailableError) as caught:
        await client.get_contact("acc-1")
    _no_address(caught)


async def test_a_network_failure_is_unavailable_for_contacts() -> None:
    def fail(request: httpx.Request) -> httpx.Response:
        # Like httpx's own errors, this one names the address it could not reach.
        raise httpx.ConnectError(f"cannot reach {request.url}", request=request)

    with pytest.raises(IdentityUnavailableError) as caught:
        await _contact_client(fail).get_contact("acc-1")
    _no_address(caught)


@pytest.mark.parametrize(
    "body",
    [b"not json", b"{}", b'{"email": 5}', b'{"email": "d@example.org", "preferred_locale": "fr"}'],
)
async def test_a_contact_of_the_wrong_shape_is_unavailable(body: bytes) -> None:
    client = _contact_client(lambda _: httpx.Response(200, content=body))
    with pytest.raises(IdentityUnavailableError) as caught:
        await client.get_contact("acc-1")
    _no_address(caught)


@pytest.mark.parametrize("key", [None, "", " "])
async def test_no_internal_key_is_unavailable_without_a_call(key: str | None) -> None:
    calls: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json={"email": "d@example.org"})

    with pytest.raises(IdentityUnavailableError):
        await _contact_client(handle, key=key).get_contact("acc-1")
    assert calls == []
