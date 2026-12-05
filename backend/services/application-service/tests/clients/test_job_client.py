"""HttpJobClient against httpx.MockTransport, with the Job_Read_Contract v1 golden
sample as the mock body (1.6, 1.9, 7.3, 13.2, 13.5, 13.6, 13.14)."""

import json
import logging
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.clients.job import HttpJobClient, JobSnapshot, JobUnavailableError

GOLDEN: dict[str, Any] = json.loads(
    (Path(__file__).parents[1] / "contracts" / "job_read_contract_v1.json").read_text("utf-8")
)
OPEN_JOB: dict[str, Any] = GOLDEN["items"][0]
CLOSED_JOB: dict[str, Any] = GOLDEN["items"][1]
OPEN_ID = uuid.UUID(OPEN_JOB["id"])
CLOSED_ID = uuid.UUID(CLOSED_JOB["id"])
MISSING_ID = uuid.UUID(GOLDEN["not_found"][0])
BASE = "http://job.internal:8003"


def _client(transport: httpx.MockTransport) -> HttpJobClient:
    return HttpJobClient(
        base_url=BASE, timeout_seconds=5, internal_api_key="job-key", transport=transport
    )


def _respond(status: int, body: object = None) -> httpx.MockTransport:
    return httpx.MockTransport(lambda _: httpx.Response(status, json=body))


def _timeout(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("timed out", request=request)


async def test_get_job_reads_only_the_snapshot_fields() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=OPEN_JOB)

    job = await _client(httpx.MockTransport(handler)).get_job(OPEN_ID)
    assert job == JobSnapshot(
        id=OPEN_ID,
        title=OPEN_JOB["title"],
        company_name=OPEN_JOB["company_name"],
        is_open=True,
        application_link=OPEN_JOB["application_link"],
        source=OPEN_JOB["source"],
        posted_by=uuid.UUID(OPEN_JOB["posted_by"]),
    )
    assert job.is_referral is False
    assert seen[0].method == "GET"
    assert seen[0].url.path == f"/internal/v1/jobs/{OPEN_ID}"
    assert seen[0].headers["X-Internal-Api-Key"] == "job-key"


async def test_get_job_closed_is_not_open() -> None:
    job = await _client(_respond(200, CLOSED_JOB)).get_job(CLOSED_ID)
    assert job is not None and job.is_open is False


async def test_get_job_404_is_none() -> None:
    assert await _client(_respond(404, {"error": {"code": "not_found"}})).get_job(OPEN_ID) is None


async def test_additive_contract_fields_are_ignored() -> None:
    body = {**OPEN_JOB, "a_future_field": {"nested": True}}
    job = await _client(_respond(200, body)).get_job(OPEN_ID)
    assert job is not None and job.title == OPEN_JOB["title"]


async def test_get_jobs_batch_with_not_found() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=GOLDEN)

    found = await _client(httpx.MockTransport(handler)).get_jobs(
        [OPEN_ID, CLOSED_ID, MISSING_ID, OPEN_ID]
    )
    assert set(found) == {OPEN_ID, CLOSED_ID}
    assert found[CLOSED_ID].is_open is False
    assert len(seen) == 1
    assert seen[0].method == "POST" and seen[0].url.path == "/internal/v1/jobs/batch"
    # Duplicates are sent once.
    assert json.loads(seen[0].content) == {"ids": [str(OPEN_ID), str(CLOSED_ID), str(MISSING_ID)]}


async def test_get_jobs_empty_makes_no_request() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        raise AssertionError("no request expected")

    assert await _client(httpx.MockTransport(handler)).get_jobs([]) == {}


async def test_get_jobs_chunks_above_100_ids() -> None:
    sizes: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sizes.append(len(json.loads(request.content)["ids"]))
        return httpx.Response(200, json={"items": [], "not_found": []})

    await _client(httpx.MockTransport(handler)).get_jobs([uuid.uuid4() for _ in range(250)])
    assert sizes == [100, 100, 50]


@pytest.mark.parametrize(
    "transport",
    [
        _respond(500),
        _respond(502),
        _respond(200, {"id": str(OPEN_ID)}),
        _respond(200, {**OPEN_JOB, "is_open": "perhaps"}),
        # A missing or mistyped source / posted_by is never defaulted (11.8).
        _respond(200, {k: v for k, v in OPEN_JOB.items() if k != "source"}),
        _respond(200, {k: v for k, v in OPEN_JOB.items() if k != "posted_by"}),
        _respond(200, {**OPEN_JOB, "posted_by": "not-a-uuid"}),
        _respond(200, {**OPEN_JOB, "source": 7}),
        _respond(200, ["not", "an", "object"]),
        _respond(200, {**OPEN_JOB, "id": str(CLOSED_ID)}),
        httpx.MockTransport(_timeout),
    ],
)
async def test_get_job_failures_are_unavailable_with_a_fixed_message(
    transport: httpx.MockTransport,
) -> None:
    with pytest.raises(JobUnavailableError) as exc_info:
        await _client(transport).get_job(OPEN_ID)
    message = str(exc_info.value)
    assert "job.internal" not in message and "http" not in message and "job-key" not in message


@pytest.mark.parametrize(
    "transport",
    [_respond(500), _respond(200, {"items": "x"}), _respond(404), httpx.MockTransport(_timeout)],
)
async def test_get_jobs_failures_are_unavailable(transport: httpx.MockTransport) -> None:
    with pytest.raises(JobUnavailableError) as exc_info:
        await _client(transport).get_jobs([OPEN_ID])
    assert "job.internal" not in str(exc_info.value)


async def test_peer_401_is_unavailable_and_logged_as_configuration(
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = _client(_respond(401, {"error": {"code": "unauthenticated"}}))
    with caplog.at_level(logging.ERROR):
        with pytest.raises(JobUnavailableError):
            await client.get_job(OPEN_ID)
        with pytest.raises(JobUnavailableError):
            await client.get_jobs([OPEN_ID])
    assert "JOB_INTERNAL_API_KEY" in caplog.text
    assert "job-key" not in caplog.text
