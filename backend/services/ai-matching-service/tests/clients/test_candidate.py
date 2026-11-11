import json

import httpx
import pytest

from app.clients.candidate import (
    CallbackRejectedError,
    CandidateServiceUnavailableError,
    FileFetchError,
    HttpStatusCallbackClient,
    TimelineEventOut,
    TimelineEventRejectedError,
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


# --- matching-and-scoring C6: override timeline event --------------------------

KEY = "shared-internal-key"


def _event(key: str = "override-1") -> TimelineEventOut:
    return TimelineEventOut(
        record_id="00000000-0000-0000-0000-000000000007",
        actor_id="acc-admin",
        detail={"job_id": "job-1", "job_title": "Backend", "score": 61, "band": "Possible_Fit"},
        idempotency_key=key,
    )


def _matching_client(handler: object, retries: int = 3) -> HttpStatusCallbackClient:
    return HttpStatusCallbackClient(
        base_url=BASE,
        timeout_seconds=1,
        retries=retries,
        backoff_seconds=0,
        internal_key=KEY,
        transport=httpx.MockTransport(handler),  # type: ignore[arg-type]
    )


async def test_timeline_event_posts_the_c6_body_with_the_internal_key() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(204)

    await _matching_client(handle).post_timeline_event(_event())

    [request] = seen
    assert request.method == "POST"
    assert request.url.path == "/internal/matching/timeline-events"
    assert request.headers["X-Internal-Key"] == KEY
    assert json.loads(request.content) == {
        "record_id": "00000000-0000-0000-0000-000000000007",
        "event_type": "match_override_recommended",
        "actor_id": "acc-admin",
        "detail": {"job_id": "job-1", "job_title": "Backend", "score": 61, "band": "Possible_Fit"},
        "idempotency_key": "override-1",
    }


async def test_parse_callbacks_never_carry_the_internal_key() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(204)

    await _matching_client(handle).report_status(
        callback_url=CALLBACK, cv_version_id="v1", attempt=1, parse_status="Parsed"
    )

    assert "X-Internal-Key" not in seen[0].headers


async def test_timeline_event_retries_transient_failures_then_succeeds() -> None:
    answers = iter([httpx.Response(503), httpx.Response(502), httpx.Response(204)])
    calls = 0

    def handle(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return next(answers)

    await _matching_client(handle).post_timeline_event(_event())

    assert calls == 3


async def test_timeline_event_gives_up_as_unavailable_after_the_retries() -> None:
    calls = 0

    def handle(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(CandidateServiceUnavailableError) as exc_info:
        await _matching_client(handle, retries=2).post_timeline_event(_event())

    assert calls == 2
    assert "candidate.internal" not in str(exc_info.value)


@pytest.mark.parametrize("status_code", [404, 422])
async def test_timeline_event_refused_by_the_owner_is_not_retried(status_code: int) -> None:
    calls = 0

    def handle(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(status_code)

    with pytest.raises(TimelineEventRejectedError):
        await _matching_client(handle).post_timeline_event(_event())

    assert calls == 1


async def test_timeline_event_with_a_rejected_key_is_a_configuration_fault() -> None:
    calls = 0

    def handle(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(401)

    with pytest.raises(CandidateServiceUnavailableError) as exc_info:
        await _matching_client(handle).post_timeline_event(_event())

    assert calls == 1
    assert KEY not in str(exc_info.value)


async def test_timeline_event_without_a_configured_key_makes_no_request() -> None:
    def handle(_: httpx.Request) -> httpx.Response:
        raise AssertionError("no request may be sent without the internal key")

    with pytest.raises(CandidateServiceUnavailableError):
        await _client(handle).post_timeline_event(_event())
