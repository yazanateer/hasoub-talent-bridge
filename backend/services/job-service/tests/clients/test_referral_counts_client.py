"""HttpReferralCountSource against httpx.MockTransport, with application-service's
Referral_Count_Contract v1 golden JSON as the mock body (applications-external-flow
11.9, 13.5, 13.13)."""

import json
import logging
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.clients.referral_counts import (
    HttpReferralCountSource,
    ReferralCountUnavailableError,
    UnavailableReferralCountSource,
    build_referral_count_source,
)
from app.core.config import Settings

GOLDEN: dict[str, Any] = json.loads(
    (Path(__file__).parents[1] / "contract" / "vendored" / "referral_counts.v1.json").read_text(
        "utf-8"
    )
)
JOB_IDS = [uuid.UUID(i) for i in GOLDEN["request"]["job_ids"]]
DB = "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy"
BASE = "http://application.internal:8004"


def _source(transport: httpx.MockTransport) -> HttpReferralCountSource:
    return HttpReferralCountSource(
        base_url=BASE, timeout_seconds=3, internal_api_key="app-key", transport=transport
    )


def _respond(status: int, body: object = None) -> httpx.MockTransport:
    return httpx.MockTransport(lambda _: httpx.Response(status, json=body))


def _timeout(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("timed out", request=request)


async def test_success_sends_the_contract_request_and_returns_integers() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=GOLDEN["response"])

    counts = await _source(httpx.MockTransport(handler)).get_counts(JOB_IDS)

    assert counts == {JOB_IDS[0]: 3, JOB_IDS[1]: 0}  # zero is a real value, not unavailable
    assert all(type(v) is int for v in counts.values())
    (request,) = seen
    assert request.method == "POST" and request.url.path == "/internal/v1/referral-counts"
    assert request.headers["X-Internal-Api-Key"] == "app-key"
    assert json.loads(request.content) == GOLDEN["request"]


async def test_no_ids_makes_no_request() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        raise AssertionError("no request expected")

    assert await _source(httpx.MockTransport(handler)).get_counts([]) == {}


async def test_more_than_100_ids_are_sent_in_chunks() -> None:
    sizes: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        ids = json.loads(request.content)["job_ids"]
        sizes.append(len(ids))
        return httpx.Response(200, json={"counts": dict.fromkeys(ids, 1)})

    ids = [uuid.uuid4() for _ in range(230)]
    counts = await _source(httpx.MockTransport(handler)).get_counts([*ids, ids[0]])
    assert sizes == [100, 100, 30]
    assert len(counts) == 230 and set(counts.values()) == {1}


@pytest.mark.parametrize(
    "transport",
    [
        _respond(401, {"error": {"code": "unauthenticated"}}),
        _respond(500),
        _respond(422),
        _respond(200, {"nope": 1}),
        _respond(200, ["x"]),
        _respond(200, {"counts": {str(JOB_IDS[0]): -1, str(JOB_IDS[1]): 0}}),
        _respond(200, {"counts": {str(JOB_IDS[0]): "3", str(JOB_IDS[1]): 0}}),
        _respond(200, {"counts": {str(JOB_IDS[0]): 1.5, str(JOB_IDS[1]): 0}}),
        _respond(200, {"counts": {str(JOB_IDS[0]): None, str(JOB_IDS[1]): 0}}),
        _respond(200, {"counts": {str(JOB_IDS[0]): 2}}),  # a requested id is missing
        httpx.MockTransport(_timeout),
    ],
    ids=[
        "401",
        "500",
        "422",
        "malformed",
        "not-an-object",
        "negative",
        "string",
        "float",
        "null",
        "missing-id",
        "timeout",
    ],
)
async def test_every_failure_is_unavailable_with_a_fixed_message(
    transport: httpx.MockTransport,
) -> None:
    with pytest.raises(ReferralCountUnavailableError) as exc_info:
        await _source(transport).get_counts(JOB_IDS)
    message = str(exc_info.value)
    assert "application.internal" not in message
    assert "http" not in message and "app-key" not in message


async def test_key_mismatch_is_logged_as_configuration(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.ERROR), pytest.raises(ReferralCountUnavailableError):
        await _source(_respond(401)).get_counts(JOB_IDS)
    assert "APPLICATION_INTERNAL_API_KEY" in caplog.text and "app-key" not in caplog.text


async def test_build_referral_count_source() -> None:
    settings = Settings.model_validate({"database_url": DB, "application_service_base_url": BASE})
    assert settings.referral_count_source_kind == "unavailable"  # the default is unchanged
    assert isinstance(
        build_referral_count_source("unavailable", settings), UnavailableReferralCountSource
    )
    http = build_referral_count_source(" HTTP ", settings)
    assert isinstance(http, HttpReferralCountSource)
    await http.aclose()
    with pytest.raises(ValueError, match="REFERRAL_COUNT_SOURCE_KIND"):
        build_referral_count_source("sqs", settings)


async def test_build_http_source_without_explicit_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("DATABASE_URL", DB)
    get_settings.cache_clear()
    try:
        source = build_referral_count_source("http")
        assert isinstance(source, HttpReferralCountSource)
        await source.aclose()
    finally:
        get_settings.cache_clear()


async def test_unavailable_source_still_raises() -> None:
    with pytest.raises(ReferralCountUnavailableError):
        await UnavailableReferralCountSource().get_counts(JOB_IDS)
