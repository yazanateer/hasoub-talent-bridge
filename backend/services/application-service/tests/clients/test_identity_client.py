"""HttpIdentityClient against httpx.MockTransport (8.9, 12.6, 13.4, 13.8, 13.14)."""

import logging
import uuid

import httpx
import pytest

from app.clients.identity import (
    ContactNotFoundError,
    HttpIdentityClient,
    IdentityUnauthenticatedError,
    IdentityUnavailableError,
    Recipient,
    UnrecognizedRoleError,
)
from app.services.session import Role, Session

ACCOUNT = uuid.UUID("9a8b7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d")
# identity-service's published /auth/me example (AccountRead); only id and role are read.
ME = {
    "id": str(ACCOUNT),
    "email": "sara@example.com",
    "role": "Candidate",
    "account_state": "Active",
    "preferred_locale": "ar",
    "created_at": "2026-11-14T09:00:00Z",
}
BASE = "http://identity.internal:8001"


def _client(handler: httpx.MockTransport) -> HttpIdentityClient:
    return HttpIdentityClient(
        base_url=BASE, timeout_seconds=5, internal_api_key="the-key", transport=handler
    )


def _respond(status: int, body: object = None) -> httpx.MockTransport:
    return httpx.MockTransport(lambda _: httpx.Response(status, json=body))


def _raise(_: httpx.Request) -> httpx.Response:
    raise httpx.ConnectTimeout("timed out")


async def test_resolve_session_success_sends_the_bearer_token() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=ME)

    session = await _client(httpx.MockTransport(handler)).resolve_session("tok")
    assert session == Session(account_id=ACCOUNT, role=Role.CANDIDATE)
    assert seen[0].url.path == "/auth/me"
    assert seen[0].headers["Authorization"] == "Bearer tok"


async def test_resolve_session_401_is_unauthenticated() -> None:
    with pytest.raises(IdentityUnauthenticatedError):
        await _client(_respond(401, {"detail": "no"})).resolve_session("tok")


async def test_resolve_session_unrecognized_role() -> None:
    with pytest.raises(UnrecognizedRoleError):
        await _client(_respond(200, {**ME, "role": "Superuser"})).resolve_session("tok")


@pytest.mark.parametrize(
    "transport",
    [
        _respond(500),
        _respond(503),
        _respond(200, {"role": "Candidate"}),
        _respond(200, "nonsense"),
        httpx.MockTransport(_raise),
    ],
)
async def test_resolve_session_unavailable(transport: httpx.MockTransport) -> None:
    with pytest.raises(IdentityUnavailableError) as exc_info:
        await _client(transport).resolve_session("tok")
    assert "identity.internal" not in str(exc_info.value)
    assert "http" not in str(exc_info.value)


async def test_get_contact_success_sends_the_internal_key() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"email": "sara@example.com", "preferred_locale": "he"})

    recipient = await _client(httpx.MockTransport(handler)).get_contact(ACCOUNT)
    assert recipient == Recipient(email="sara@example.com", locale="he")
    assert seen[0].url.path == f"/internal/v1/accounts/{ACCOUNT}/contact"
    assert seen[0].headers["X-Internal-Api-Key"] == "the-key"
    # The address never appears in a repr, so it cannot slip into a log line.
    assert "sara@example.com" not in repr(recipient)


async def test_get_contact_404() -> None:
    with pytest.raises(ContactNotFoundError):
        await _client(_respond(404, {"error": {}})).get_contact(ACCOUNT)


async def test_get_contact_key_mismatch_is_unavailable_and_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.ERROR), pytest.raises(IdentityUnavailableError):
        await _client(_respond(401)).get_contact(ACCOUNT)
    assert "IDENTITY_INTERNAL_API_KEY" in caplog.text
    assert "the-key" not in caplog.text


@pytest.mark.parametrize(
    "transport", [_respond(500), _respond(200, {"nope": 1}), httpx.MockTransport(_raise)]
)
async def test_get_contact_unavailable(transport: httpx.MockTransport) -> None:
    with pytest.raises(IdentityUnavailableError) as exc_info:
        await _client(transport).get_contact(ACCOUNT)
    assert "identity.internal" not in str(exc_info.value)
