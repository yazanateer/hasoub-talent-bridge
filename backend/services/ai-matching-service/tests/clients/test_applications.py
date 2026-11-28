"""AppliedJobsClient against a stub of application-service (job-alerts 3.1; 1.4, NFR 2.2)."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.clients.applications import (
    BATCH_SIZE,
    PATH,
    AppliedJobsClient,
    AppliedJobsUnavailableError,
)

BASE = "http://applications.internal:8004"
KEY = "test-application-key"
GOLDEN: dict[str, Any] = json.loads(
    (Path(__file__).parents[1] / "contracts" / "applied_jobs_v1.json").read_text("utf-8")
)


class Peer:
    """application-service's contract: every asked id answered, from ``applied``."""

    def __init__(self, applied: dict[str, list[str]] | None = None) -> None:
        self.applied = applied or {}
        self.requests: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        asked = json.loads(request.content)["account_ids"]
        return httpx.Response(200, json={"applied": {a: self.applied.get(a, []) for a in asked}})

    def bodies(self) -> list[list[str]]:
        return [json.loads(r.content)["account_ids"] for r in self.requests]


def _client(handler: Any, key: str | None = KEY) -> AppliedJobsClient:
    return AppliedJobsClient(
        base_url=BASE,
        internal_api_key=key,
        timeout_seconds=1,
        transport=httpx.MockTransport(handler),
    )


async def test_posts_the_ids_with_the_key_and_answers_sets() -> None:
    peer = Peer({"acc-1": ["job-1", "job-2"]})
    applied = await _client(peer.handle).applied_jobs(["acc-1", "acc-2"])

    assert applied == {"acc-1": {"job-1", "job-2"}, "acc-2": set()}
    [request] = peer.requests
    assert (request.method, request.url.path) == ("POST", PATH)
    assert request.headers["X-Internal-Api-Key"] == KEY
    assert json.loads(request.content) == {"account_ids": ["acc-1", "acc-2"]}


async def test_reads_the_published_golden_answer() -> None:
    asked = GOLDEN["request"]["account_ids"]
    client = _client(lambda _: httpx.Response(200, json=GOLDEN["response"]))

    applied = await client.applied_jobs(asked)

    assert applied == {a: set(jobs) for a, jobs in GOLDEN["response"]["applied"].items()}


async def test_asks_in_batches_of_one_hundred_without_repeats() -> None:
    peer = Peer({"acc-149": ["job-x"]})
    ids = [f"acc-{n}" for n in range(250)]

    applied = await _client(peer.handle).applied_jobs([*ids, "acc-3", "acc-149"])

    assert BATCH_SIZE == 100
    assert [len(batch) for batch in peer.bodies()] == [100, 100, 50]
    assert sum(peer.bodies(), []) == ids
    assert len(applied) == 250 and applied["acc-149"] == {"job-x"}


async def test_no_ids_makes_no_call() -> None:
    peer = Peer()
    assert await _client(peer.handle).applied_jobs([]) == {}
    assert peer.requests == []


@pytest.mark.parametrize("key", [None, "", "  "])
async def test_no_key_configured_is_unavailable_without_a_call(key: str | None) -> None:
    peer = Peer()
    with pytest.raises(AppliedJobsUnavailableError):
        await _client(peer.handle, key=key).applied_jobs(["acc-1"])
    assert peer.requests == []


def _assert_no_address(exc: pytest.ExceptionInfo[AppliedJobsUnavailableError]) -> None:
    text = str(exc.value) + repr(exc.value)
    assert "applications.internal" not in text and "8004" not in text and PATH not in text


@pytest.mark.parametrize("status", [401, 403, 404, 422, 500, 502, 503])
async def test_any_other_status_is_unavailable(status: int) -> None:
    client = _client(lambda _: httpx.Response(status, json={"detail": "no"}))
    with pytest.raises(AppliedJobsUnavailableError) as caught:
        await client.applied_jobs(["acc-1"])
    _assert_no_address(caught)


@pytest.mark.parametrize("kind", [httpx.ConnectError, httpx.ReadTimeout], ids=["down", "timeout"])
async def test_a_network_failure_is_unavailable_without_the_address(
    kind: type[httpx.TransportError],
) -> None:
    raised: list[Exception] = []

    def fail(request: httpx.Request) -> httpx.Response:
        # Like httpx's own errors, this one names the address it could not reach.
        error = kind(f"cannot reach {request.url}", request=request)
        raised.append(error)
        raise error

    with pytest.raises(AppliedJobsUnavailableError) as caught:
        await _client(fail).applied_jobs(["acc-1"])
    _assert_no_address(caught)
    assert caught.value.__cause__ is raised[0]


@pytest.mark.parametrize(
    "body",
    [
        b"not json",
        b"{}",
        b'{"applied": {"acc-1": "job-1"}}',
        b'{"applied": {"acc-1": [1]}}',
        b'{"applied": {}}',  # an asked id missing
        b'{"applied": {"acc-1": [], "acc-9": []}}',  # an id never asked
    ],
)
async def test_an_answer_of_the_wrong_shape_is_unavailable(body: bytes) -> None:
    client = _client(lambda _: httpx.Response(200, content=body))
    with pytest.raises(AppliedJobsUnavailableError) as caught:
        await client.applied_jobs(["acc-1"])
    _assert_no_address(caught)


async def test_one_failed_batch_fails_the_whole_call() -> None:
    """The run never acts on a partial answer."""
    peer = Peer()

    def second_fails(request: httpx.Request) -> httpx.Response:
        if len(peer.requests) == 1:
            peer.requests.append(request)
            return httpx.Response(503)
        return peer.handle(request)

    with pytest.raises(AppliedJobsUnavailableError):
        await _client(second_fails).applied_jobs([f"acc-{n}" for n in range(150)])
    assert len(peer.requests) == 2
