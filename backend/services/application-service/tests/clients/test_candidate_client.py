"""HttpCandidateClient against httpx.MockTransport, with candidate-service's golden
contract JSON as the mock bodies (1.7, 7.11, 7.12, 10.1, 10.5, 13.3, 13.7)."""

import json
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.clients.candidate import (
    AlreadyPlaced,
    CandidateSummary,
    CandidateUnavailableError,
    Conflict,
    HttpCandidateClient,
    LifecycleState,
    NoRecord,
    Placed,
    PlacementRequest,
    Unavailable,
)

CONTRACTS = Path(__file__).parents[1] / "contracts"
LOOKUP: dict[str, Any] = json.loads((CONTRACTS / "applications_lookup_v1.json").read_text("utf-8"))
PLACEMENT: dict[str, Any] = json.loads(
    (CONTRACTS / "applications_placement_v1.json").read_text("utf-8")
)
BASE = "http://candidate.internal:8002"


def _client(transport: httpx.MockTransport) -> HttpCandidateClient:
    return HttpCandidateClient(
        base_url=BASE, timeout_seconds=5, internal_key="cand-key", transport=transport
    )


def _respond(status: int, body: object = None) -> httpx.MockTransport:
    return httpx.MockTransport(lambda _: httpx.Response(status, json=body))


def _timeout(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectTimeout("timed out", request=request)


def _placement_request() -> PlacementRequest:
    body = PLACEMENT["request"]
    return PlacementRequest(
        account_identifier=uuid.UUID(body["account_identifier"]),
        application_id=uuid.UUID(body["application_id"]),
        actor_id=body["actor_id"],
        actor_kind=body["actor_kind"],
        idempotency_key=body["idempotency_key"],
    )


# --- GET /candidates/me ---------------------------------------------------------


@pytest.mark.parametrize(
    "state", ["Registered", "Under_Review", "One_on_One_Scheduled", "Approved_Active", "Placed"]
)
async def test_own_lifecycle_states(state: str) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        # Everything but lifecycle_state is discarded, notes included.
        return httpx.Response(200, json={"lifecycle_state": state, "full_name": "Dana"})

    assert await _client(httpx.MockTransport(handler)).get_own_lifecycle("tok") == LifecycleState(
        state
    )
    assert seen[0].url.path == "/candidates/me"
    assert seen[0].headers["Authorization"] == "Bearer tok"
    assert "X-Internal-Key" not in seen[0].headers


async def test_own_lifecycle_404_is_no_record() -> None:
    assert await _client(_respond(404)).get_own_lifecycle("tok") == NoRecord()


@pytest.mark.parametrize(
    "transport",
    [_respond(500), _respond(401), _respond(200, {"x": 1}), httpx.MockTransport(_timeout)],
)
async def test_own_lifecycle_unavailable(transport: httpx.MockTransport) -> None:
    assert await _client(transport).get_own_lifecycle("tok") == Unavailable()


# --- lookup ---------------------------------------------------------------------


async def test_lookup_success_with_partial_not_found() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=LOOKUP["response"])

    ids = [uuid.UUID(i) for i in LOOKUP["request"]["account_identifiers"]]
    found = await _client(httpx.MockTransport(handler)).lookup_candidates(ids)
    item = LOOKUP["response"]["items"][0]
    assert found == {
        ids[0]: CandidateSummary(
            account_identifier=ids[0],
            record_id=uuid.UUID(item["record_id"]),
            full_name=item["full_name"],
            lifecycle_state=item["lifecycle_state"],
        )
    }
    assert seen[0].url.path == "/internal/v1/applications/candidates/lookup"
    assert seen[0].headers["X-Internal-Key"] == "cand-key"
    assert json.loads(seen[0].content) == LOOKUP["request"]


async def test_lookup_empty_makes_no_request() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        raise AssertionError("no request expected")

    assert await _client(httpx.MockTransport(handler)).lookup_candidates([]) == {}


async def test_lookup_chunks_above_100_ids() -> None:
    sizes: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sizes.append(len(json.loads(request.content)["account_identifiers"]))
        return httpx.Response(200, json={"items": [], "not_found": []})

    await _client(httpx.MockTransport(handler)).lookup_candidates(
        [uuid.uuid4() for _ in range(130)]
    )
    assert sizes == [100, 30]


@pytest.mark.parametrize(
    "transport",
    [
        _respond(500),
        _respond(401),
        _respond(404),
        _respond(200, {"items": [{"full_name": "x"}]}),
        httpx.MockTransport(_timeout),
    ],
)
async def test_lookup_errors_are_unavailable(transport: httpx.MockTransport) -> None:
    with pytest.raises(CandidateUnavailableError) as exc_info:
        await _client(transport).lookup_candidates([uuid.uuid4()])
    assert "candidate.internal" not in str(exc_info.value)


# --- placement ------------------------------------------------------------------


async def test_placement_200_sends_the_contract_body() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=PLACEMENT["response"])

    outcome = await _client(httpx.MockTransport(handler)).request_placement(_placement_request())
    assert outcome == Placed()
    assert seen[0].url.path == "/internal/v1/applications/placements"
    assert seen[0].headers["X-Internal-Key"] == "cand-key"
    assert json.loads(seen[0].content) == PLACEMENT["request"]


async def test_placement_already_placed() -> None:
    client = _client(_respond(200, PLACEMENT["already_placed_response"]))
    assert await client.request_placement(_placement_request()) == AlreadyPlaced()


async def test_placement_409_is_a_conflict_with_the_current_state() -> None:
    client = _client(_respond(409, PLACEMENT["conflict_response"]))
    assert await client.request_placement(_placement_request()) == Conflict(
        current_state="Under_Review"
    )
    # A conflict with an unreadable body is still a conflict.
    assert await _client(_respond(409, ["?"])).request_placement(_placement_request()) == Conflict(
        current_state=None
    )


async def test_placement_404_is_no_record() -> None:
    assert await _client(_respond(404)).request_placement(_placement_request()) == NoRecord()


@pytest.mark.parametrize(
    "transport",
    [
        _respond(500),
        _respond(401),
        _respond(422),
        _respond(200, {"lifecycle_state": "Placed"}),
        httpx.MockTransport(_timeout),
    ],
)
async def test_placement_unavailable(transport: httpx.MockTransport) -> None:
    assert await _client(transport).request_placement(_placement_request()) == Unavailable()
