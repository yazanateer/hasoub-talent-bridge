import json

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


def _client(handler: httpx.MockTransport) -> HttpAiMatchingClient:
    return HttpAiMatchingClient(base_url=BASE, timeout_seconds=1, transport=handler)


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
