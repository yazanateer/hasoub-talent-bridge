"""HttpIdentityClient's HL recipients and Referrer contact lookups (threads 14.7, 14.9,
14.11, 19.7, 19.15), against identity-service's vendored golden JSON."""

import json
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.clients.identity import (
    AccountNotFoundError,
    HlRecipient,
    HttpIdentityClient,
    IdentityUnavailableError,
)

VENDORED = Path(__file__).parents[1] / "contract" / "vendored"
EXAMPLE: dict[str, Any] = json.loads((VENDORED / "hl_recipients.v1.example.json").read_text())
UNAUTHORIZED: dict[str, Any] = json.loads(
    (VENDORED / "hl_recipients.v1.unauthorized.json").read_text()
)


def _client(handler: Any) -> HttpIdentityClient:
    return HttpIdentityClient(
        base_url="http://identity.internal:8001",
        timeout_seconds=5,
        internal_api_key="the-key",
        transport=httpx.MockTransport(handler),
    )


async def test_hl_recipients_success() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=EXAMPLE)

    item = EXAMPLE["recipients"][0]
    assert await _client(handler).list_hl_recipients() == [
        HlRecipient(uuid.UUID(item["account_id"]), item["email"], item["locale"])
    ]
    (request,) = seen
    assert request.url.path == "/internal/v1/hl-recipients"
    assert request.headers["X-Internal-Api-Key"] == "the-key"


async def test_hl_recipients_empty_is_success() -> None:
    client = _client(lambda _: httpx.Response(200, json={"recipients": []}))
    assert await client.list_hl_recipients() == []


async def test_hl_recipients_unauthorized_is_unavailable() -> None:
    client = _client(lambda _: httpx.Response(UNAUTHORIZED["status"], json=UNAUTHORIZED["body"]))
    with pytest.raises(IdentityUnavailableError):
        await client.list_hl_recipients()


async def test_hl_recipients_timeout_hides_the_internal_address() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timed out", request=request)

    with pytest.raises(IdentityUnavailableError) as caught:
        await _client(handler).list_hl_recipients()
    assert "identity.internal" not in str(caught.value)


async def test_referrer_contact_reuses_the_contact_contract() -> None:
    account = uuid.uuid4()

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == f"/internal/accounts/{account}/contact"
        return httpx.Response(200, json={"email": "r@example.com", "preferred_locale": "zz"})

    contact = await _client(handler).get_contact(account)
    assert (contact.email, contact.locale) == ("r@example.com", "en")


@pytest.mark.parametrize(
    ("status", "error"),
    [(404, AccountNotFoundError), (401, IdentityUnavailableError), (500, IdentityUnavailableError)],
)
async def test_contact_errors(status: int, error: type[Exception]) -> None:
    with pytest.raises(error):
        await _client(lambda _: httpx.Response(status)).get_contact(uuid.uuid4())
