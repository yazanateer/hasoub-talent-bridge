"""Candidate_Activity_Source against a fake transport (admin-dashboard-and-analytics 2.2, 7.6)."""

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.clients.application_activity import (
    CandidateActivityUnavailableError,
    HttpCandidateActivitySource,
    UnavailableCandidateActivitySource,
    build_candidate_activity_source,
)
from app.core.config import Settings

GOLDEN: dict[str, Any] = json.loads(
    (Path(__file__).parents[1] / "contracts" / "candidate_activity_v1.json").read_text("utf-8")
)
KEY = "test-application-key"


def _source(handler: Any) -> HttpCandidateActivitySource:
    return HttpCandidateActivitySource(
        base_url="http://application.internal:8004",
        timeout_seconds=1,
        internal_api_key=KEY,
        transport=httpx.MockTransport(handler),
    )


async def test_golden_body_is_read_and_the_key_is_sent() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=GOLDEN["response"])

    result = await _source(handler).last_activity(GOLDEN["request"]["account_ids"])

    active = GOLDEN["request"]["account_ids"][0]
    assert result == {active: datetime(2026, 11, 19, 12, 0, tzinfo=UTC)}
    assert seen[0].url.path == "/internal/v1/candidate-activity"
    assert seen[0].headers["X-Internal-Api-Key"] == KEY
    assert json.loads(seen[0].content) == GOLDEN["request"]


async def test_batches_of_100_and_ids_that_are_not_uuids_are_skipped() -> None:
    sizes: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        ids = json.loads(request.content)["account_ids"]
        sizes.append(len(ids))
        return httpx.Response(200, json={"last_activity": {ids[0]: "2026-11-01T00:00:00Z"}})

    ids = [str(uuid.uuid4()) for _ in range(230)]
    result = await _source(handler).last_activity([*ids, ids[0], "legacy-account"])

    assert sizes == [100, 100, 30]
    assert set(result) == {ids[0], ids[100], ids[200]}


async def test_an_unasked_account_in_the_answer_is_ignored() -> None:
    asked, stranger = str(uuid.uuid4()), str(uuid.uuid4())

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"last_activity": {stranger: "2026-11-01T00:00:00Z"}})

    assert await _source(handler).last_activity([asked]) == {}


async def test_no_ids_makes_no_request() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no request expected")

    assert await _source(handler).last_activity([]) == {}


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(401, json={"error": {"code": "unauthenticated"}}),
        httpx.Response(503, text="down"),
        httpx.Response(200, text="not json"),
        httpx.Response(200, json={"last_activity": {"x": "2026-11-01T00:00:00Z"}}),
        httpx.Response(200, json={"last_activity": {str(uuid.uuid4()): "2026-11-01T00:00:00"}}),
        httpx.Response(200, json={}),
    ],
)
async def test_bad_answers_are_unavailable_with_a_fixed_message(response: httpx.Response) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return response

    with pytest.raises(CandidateActivityUnavailableError) as caught:
        await _source(handler).last_activity([str(uuid.uuid4())])
    assert "application.internal" not in str(caught.value)


async def test_a_timeout_is_unavailable_without_the_address() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    with pytest.raises(CandidateActivityUnavailableError) as caught:
        await _source(handler).last_activity([str(uuid.uuid4())])
    assert str(caught.value) == "application-service request failed"


async def test_the_unavailable_kind_always_raises() -> None:
    with pytest.raises(CandidateActivityUnavailableError):
        await UnavailableCandidateActivitySource().last_activity([str(uuid.uuid4())])


def test_the_kind_selects_the_implementation() -> None:
    url = "postgresql+asyncpg://x/y"
    assert isinstance(
        build_candidate_activity_source(Settings(database_url=url)),
        UnavailableCandidateActivitySource,
    )
    assert isinstance(
        build_candidate_activity_source(
            Settings(database_url=url, candidate_activity_source_kind="http")
        ),
        HttpCandidateActivitySource,
    )
