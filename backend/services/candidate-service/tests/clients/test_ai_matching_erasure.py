"""Contract tests for AiMatchingClient.erase_artifacts against a stubbed peer (13.5, 13.7)."""

import json

import httpx
import pytest

from app.clients.ai_matching import (
    AiMatchingUnavailableError,
    ErasureRequest,
    HttpAiMatchingClient,
)
from app.core.config import MAX_AI_MATCHING_TIMEOUT_SECONDS

BASE = "http://ai-matching.internal:8005"
REQ = ErasureRequest(erasure_id="e-1", record_id="r-1", cv_version_ids=["v1", "v2"])


class StubPeer:
    """ai-matching-service's erasure contract: idempotent per erasure id."""

    def __init__(self) -> None:
        self.bodies: list[dict[str, object]] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.bodies.append(body)
        return httpx.Response(
            200,
            json={
                "erasure_id": body["erasure_id"],
                "erased_cv_version_ids": body["cv_version_ids"],
            },
        )


def _client(handler: httpx.MockTransport, timeout: float = 1) -> HttpAiMatchingClient:
    return HttpAiMatchingClient(
        base_url=BASE, timeout_seconds=timeout, internal_key="test-internal-key", transport=handler
    )


async def test_posts_the_contract_body_and_repeats_idempotently() -> None:
    peer = StubPeer()
    client = _client(httpx.MockTransport(peer.handle))
    first = await client.erase_artifacts(REQ)
    second = await client.erase_artifacts(REQ)
    assert peer.bodies == [REQ.model_dump(exclude_none=True)] * 2
    assert first == second
    assert first.erased_cv_version_ids == ["v1", "v2"]


@pytest.mark.parametrize("status", [404, 409, 500, 503])
async def test_non_success_status_is_unavailable(status: int) -> None:
    client = _client(httpx.MockTransport(lambda r: httpx.Response(status, json={})))
    with pytest.raises(AiMatchingUnavailableError):
        await client.erase_artifacts(REQ)


async def test_connection_failure_and_timeout_are_unavailable_without_the_address() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    def slow(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    for handler in (refuse, slow):
        with pytest.raises(AiMatchingUnavailableError) as exc:
            await _client(httpx.MockTransport(handler)).erase_artifacts(REQ)
        assert BASE not in str(exc.value) and "ai-matching.internal" not in str(exc.value)


async def test_mismatched_or_invalid_ack_is_unavailable() -> None:
    wrong = httpx.MockTransport(
        lambda r: httpx.Response(200, json={"erasure_id": "other", "erased_cv_version_ids": []})
    )
    with pytest.raises(AiMatchingUnavailableError):
        await _client(wrong).erase_artifacts(REQ)
    garbage = httpx.MockTransport(lambda r: httpx.Response(200, content=b"not json"))
    with pytest.raises(AiMatchingUnavailableError):
        await _client(garbage).erase_artifacts(REQ)


def test_configured_timeout_is_honoured_and_bounded() -> None:
    client = _client(httpx.MockTransport(StubPeer().handle), timeout=12)
    assert client._http.timeout.read == 12
    assert MAX_AI_MATCHING_TIMEOUT_SECONDS == 30


async def test_sends_the_account_identifier_when_known() -> None:
    """job-alerts 1.2: the optional field travels as a plain string."""
    peer = StubPeer()
    client = _client(httpx.MockTransport(peer.handle))
    req = ErasureRequest(
        erasure_id="e-2", record_id="r-2", cv_version_ids=["v1"], account_identifier="acc-2"
    )
    await client.erase_artifacts(req)
    assert peer.bodies == [
        {
            "erasure_id": "e-2",
            "record_id": "r-2",
            "cv_version_ids": ["v1"],
            "account_identifier": "acc-2",
        }
    ]


async def test_leaves_the_field_out_when_the_account_is_unknown() -> None:
    """The body stays exactly the original contract, so an older peer accepts it."""
    peer = StubPeer()
    client = _client(httpx.MockTransport(peer.handle))
    await client.erase_artifacts(REQ)
    assert peer.bodies == [
        {"erasure_id": "e-1", "record_id": "r-1", "cv_version_ids": ["v1", "v2"]}
    ]
