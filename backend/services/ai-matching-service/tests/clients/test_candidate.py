import json

import httpx
import pytest

from app.clients.candidate import (
    CallbackRejectedError,
    CandidateServiceUnavailableError,
    FileFetchError,
    HttpStatusCallbackClient,
)

BASE = "http://candidate.internal:8002"
CALLBACK = "/internal/cv-versions/v1/parse-status?token=abc"


def _client(handler: object, retries: int = 3) -> HttpStatusCallbackClient:
    return HttpStatusCallbackClient(
        base_url=BASE,
        timeout_seconds=1,
        retries=retries,
        backoff_seconds=0,
        transport=httpx.MockTransport(handler),  # type: ignore[arg-type]
    )


async def test_report_posts_contract_body_to_the_configured_base() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(204)

    # An absolute callback URL is reduced to its path and query on the base.
    await _client(handle).report_status(
        callback_url="http://evil.example" + CALLBACK,
        cv_version_id="v1",
        attempt=2,
        parse_status="Parsed",
    )
    [request] = seen
    assert str(request.url) == BASE + CALLBACK
    assert json.loads(request.content) == {"attempt": 2, "parse_status": "Parsed"}


async def test_transient_failures_are_retried_then_succeed() -> None:
    responses = iter([httpx.Response(503), httpx.Response(204)])
    calls: list[int] = []

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return next(responses)

    await _client(handle).report_status(
        callback_url=CALLBACK, cv_version_id="v1", attempt=1, parse_status="Failed"
    )
    assert len(calls) == 2


async def test_persistent_failure_and_rejection() -> None:
    def refused(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(CandidateServiceUnavailableError) as exc_info:
        await _client(refused).report_status(
            callback_url=CALLBACK, cv_version_id="v1", attempt=1, parse_status="Parsed"
        )
    assert "candidate.internal" not in str(exc_info.value)

    calls: list[int] = []

    def forbidden(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(403)

    with pytest.raises(CallbackRejectedError):
        await _client(forbidden).report_status(
            callback_url=CALLBACK, cv_version_id="v1", attempt=1, parse_status="Parsed"
        )
    assert len(calls) == 1  # 4xx is not retried
    with pytest.raises(CallbackRejectedError):
        await _client(forbidden).report_status(
            callback_url=CALLBACK, cv_version_id="other", attempt=1, parse_status="Parsed"
        )


async def test_fetch_file_resolves_relative_urls_and_fails_cleanly() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/cv-files/cv/x":
            return httpx.Response(200, content=b"%PDF-1.4")
        return httpx.Response(403)

    client = _client(handle)
    assert await client.fetch_original_file("/cv-files/cv/x?expires=1&signature=s") == b"%PDF-1.4"
    with pytest.raises(FileFetchError):
        await client.fetch_original_file("/cv-files/cv/expired?expires=1&signature=s")
