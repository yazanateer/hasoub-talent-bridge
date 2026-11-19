"""HttpIdentityClient against identity-service's HL recipients and contact contracts
(threads 14.7, 14.9, 14.11, 19.5, 19.15), using the vendored golden JSON."""

import json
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

CONTRACTS = Path(__file__).parents[1] / "contracts"
EXAMPLE: dict[str, Any] = json.loads((CONTRACTS / "hl_recipients.v1.example.json").read_text())
UNAUTHORIZED: dict[str, Any] = json.loads(
    (CONTRACTS / "hl_recipients.v1.unauthorized.json").read_text()
)


def _client(handler: Any) -> HttpIdentityClient:
    return HttpIdentityClient(
        base_url="http://identity.internal:8001",
        timeout_seconds=5,
        internal_api_key="the-key",
        transport=httpx.MockTransport(handler),
    )


async def test_success_parses_the_contract_and_sends_the_internal_key() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=EXAMPLE)

    recipients = await _client(handler).list_hl_recipients()
    item = EXAMPLE["recipients"][0]
    assert recipients == [HlRecipient(item["account_id"], item["email"], item["locale"])]
    (request,) = seen
    assert request.url.path == "/internal/v1/hl-recipients"
    assert request.headers["X-Internal-Api-Key"] == "the-key"
    assert "Authorization" not in request.headers


async def test_empty_list_is_a_success() -> None:
    client = _client(lambda _: httpx.Response(200, json={"recipients": []}))
    assert await client.list_hl_recipients() == []


async def test_unknown_locale_falls_back_to_english() -> None:
    body = {"recipients": [{**EXAMPLE["recipients"][0], "locale": "fr"}]}
    (recipient,) = await _client(lambda _: httpx.Response(200, json=body)).list_hl_recipients()
    assert recipient.locale == "en"


async def test_rejected_key_is_unavailable_not_a_user_error() -> None:
    client = _client(lambda _: httpx.Response(UNAUTHORIZED["status"], json=UNAUTHORIZED["body"]))
    with pytest.raises(IdentityUnavailableError):
        await client.list_hl_recipients()


@pytest.mark.parametrize("response", [httpx.Response(500), httpx.Response(200, json={"items": []})])
async def test_errors_and_bad_bodies_are_unavailable(response: httpx.Response) -> None:
    with pytest.raises(IdentityUnavailableError):
        await _client(lambda _: response).list_hl_recipients()


async def test_timeout_is_unavailable_without_the_internal_address() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    with pytest.raises(IdentityUnavailableError) as caught:
        await _client(handler).list_hl_recipients()
    assert "identity.internal" not in str(caught.value)


async def test_candidate_contact_reuses_the_existing_contact_contract() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/internal/accounts/acc-1/contact"
        return httpx.Response(200, json={"email": "c@example.com", "preferred_locale": "he"})

    contact = await _client(handler).get_contact("acc-1")
    assert (contact.email, contact.locale) == ("c@example.com", "he")
    with pytest.raises(AccountNotFoundError):
        await _client(lambda _: httpx.Response(404)).get_contact("acc-1")
