import json
import uuid
from datetime import UTC, datetime

import httpx
import pytest

from app.clients.ai_matching import (
    AiMatchingUnavailableError,
    HttpAiMatchingClient,
    ParseRequest,
)

BASE = "http://ai-matching.internal:8005"
REQ = ParseRequest(
    cv_version_id="v1",
    attempt=1,
    file_url="/cv-files/cv/x?expires=1&signature=s",
    file_type="application/pdf",
    callback_url="/internal/cv-versions/v1/parse-status?token=t",
)


KEY = "shared-internal-key"
RECORD_ID = uuid.UUID(int=7)
FACTS_VERSION_ID = uuid.UUID(int=9)
AT = datetime(2026, 11, 9, 12, 0, tzinfo=UTC)


def _client(handler: httpx.MockTransport) -> HttpAiMatchingClient:
    return HttpAiMatchingClient(
        base_url=BASE, timeout_seconds=1, internal_key=KEY, transport=handler
    )


async def test_request_parse_posts_contract_body_and_reads_accepted() -> None:
    seen: dict[str, object] = {}

    def handle(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["body"] = json.loads(request.content)
        return httpx.Response(202, json={"cv_version_id": "v1", "parse_status": "Parsing"})

    accepted = await _client(httpx.MockTransport(handle)).request_parse(REQ)
    assert seen == {"path": "/parse-jobs", "body": REQ.model_dump()}
    assert accepted.parse_status == "Parsing"


async def test_extraction_returns_fields_with_confidence_and_provenance() -> None:
    body = {
        "cv_version_id": "v1",
        "fields": [
            {
                "name": "email",
                "value": "a@b.co",
                "confidence": 0.9,
                "provenance": {"start": 0, "end": 6, "text": "a@b.co"},
            }
        ],
    }
    client = _client(httpx.MockTransport(lambda _: httpx.Response(200, json=body)))
    extraction = await client.get_structured_extraction("v1")
    assert extraction.fields[0].confidence == 0.9
    assert extraction.fields[0].provenance.end == 6


def _timeout(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("timed out", request=request)


def _refused(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("refused", request=request)


@pytest.mark.parametrize(
    "handler",
    [_timeout, _refused, lambda _: httpx.Response(500), lambda _: httpx.Response(202, text="x")],
)
async def test_faults_raise_unavailable_without_leaking_the_address(handler: object) -> None:
    client = _client(httpx.MockTransport(handler))  # type: ignore[arg-type]
    for call in (client.request_parse(REQ), client.get_structured_extraction("v1")):
        with pytest.raises(AiMatchingUnavailableError) as exc_info:
            await call
        assert "ai-matching.internal" not in str(exc_info.value)


async def test_notify_profile_confirmed_posts_c3_with_the_internal_key() -> None:
    seen: dict[str, object] = {}

    def handle(request: httpx.Request) -> httpx.Response:
        seen["method"] = request.method
        seen["path"] = request.url.path
        seen["key"] = request.headers.get("X-Internal-Key")
        seen["body"] = json.loads(request.content)
        return httpx.Response(202, json={"accepted": True})

    await _client(httpx.MockTransport(handle)).notify_profile_confirmed(
        record_id=RECORD_ID, facts_version_id=FACTS_VERSION_ID, occurred_at=AT
    )

    assert seen == {
        "method": "POST",
        "path": "/internal/profile-events",
        "key": KEY,
        "body": {
            "record_id": str(RECORD_ID),
            "facts_version_id": str(FACTS_VERSION_ID),
            "occurred_at": "2026-11-09T12:00:00Z",
        },
    }


async def test_parse_routes_do_not_carry_the_internal_key() -> None:
    keys: list[str | None] = []

    def handle(request: httpx.Request) -> httpx.Response:
        keys.append(request.headers.get("X-Internal-Key"))
        return httpx.Response(202, json={"cv_version_id": "v1", "parse_status": "Parsing"})

    await _client(httpx.MockTransport(handle)).request_parse(REQ)

    assert keys == [None]


@pytest.mark.parametrize(
    "handler", [_timeout, _refused, lambda _: httpx.Response(401), lambda _: httpx.Response(500)]
)
async def test_notify_faults_raise_unavailable_without_leaking_the_address(
    handler: object,
) -> None:
    client = _client(httpx.MockTransport(handler))  # type: ignore[arg-type]
    with pytest.raises(AiMatchingUnavailableError) as exc_info:
        await client.notify_profile_confirmed(
            record_id=RECORD_ID, facts_version_id=FACTS_VERSION_ID, occurred_at=AT
        )
    assert "ai-matching.internal" not in str(exc_info.value)
