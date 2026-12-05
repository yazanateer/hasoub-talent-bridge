"""Consumer contract tests for the peer calls referral-requests relies on (13.8).

Each client is driven by httpx.MockTransport with the owning service's golden JSON
as the body: the success response, then timeout, unreachable, error status and
malformed body. Every failure is the client's unavailable result, and no raised
message carries an internal address or key (11.5-11.8, 11.11).
"""

import json
import logging
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.clients.candidate import (
    CandidateSummary,
    HttpCandidateClient,
    NoRecord,
    Unavailable,
)
from app.clients.identity import HttpIdentityClient, IdentityUnavailableError, Recipient
from app.clients.job import HttpJobClient, JobUnavailableError

CONTRACTS = Path(__file__).parents[1] / "contracts"


def _load(name: str) -> Any:
    return json.loads((CONTRACTS / name).read_text("utf-8"))


JOBS: dict[str, Any] = _load("job_read_contract_v1.json")
LOOKUP: dict[str, Any] = _load("applications_lookup_v1.json")
HL: dict[str, Any] = _load("hl_recipients.v1.example.json")
HL_401: dict[str, Any] = _load("hl_recipients.v1.unauthorized.json")

JOB = JOBS["items"][0]
JOB_ID = uuid.UUID(JOB["id"])
KNOWN = uuid.UUID(LOOKUP["response"]["items"][0]["account_identifier"])
UNKNOWN = uuid.UUID(LOOKUP["response"]["not_found"][0])

SECRETS = (".internal", "http://", "the-key")

Handler = Callable[[httpx.Request], httpx.Response]


def _respond(status: int, body: object = None) -> Handler:
    return lambda _: httpx.Response(status, json=body)


def _timeout(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("timed out at http://x.internal", request=request)


def _unreachable(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("connection refused to http://x.internal", request=request)


def _job_client(handler: Handler) -> HttpJobClient:
    return HttpJobClient(
        base_url="http://job.internal:8003",
        timeout_seconds=5,
        internal_api_key="the-key",
        transport=httpx.MockTransport(handler),
    )


def _candidate_client(handler: Handler) -> HttpCandidateClient:
    return HttpCandidateClient(
        base_url="http://candidate.internal:8002",
        timeout_seconds=5,
        internal_key="the-key",
        transport=httpx.MockTransport(handler),
    )


def _identity_client(handler: Handler) -> HttpIdentityClient:
    return HttpIdentityClient(
        base_url="http://identity.internal:8001",
        timeout_seconds=5,
        internal_api_key="the-key",
        transport=httpx.MockTransport(handler),
    )


def _assert_clean(message: str) -> None:
    for secret in SECRETS:
        assert secret not in message, message


# --- Job_Read_Contract: source and posted_by -----------------------------------------


async def test_job_snapshot_carries_source_and_posted_by() -> None:
    referral = {**JOB, "source": "Referral"}
    job = await _job_client(_respond(200, referral)).get_job(JOB_ID)
    assert job is not None
    assert job.source == "Referral" and job.is_referral
    assert job.posted_by == uuid.UUID(JOB["posted_by"])


async def test_job_batch_carries_source_and_posted_by() -> None:
    found = await _job_client(_respond(200, JOBS)).get_jobs([JOB_ID])
    assert found[JOB_ID].source == JOB["source"]
    assert found[JOB_ID].posted_by == uuid.UUID(JOB["posted_by"])


@pytest.mark.parametrize(
    "handler",
    [
        _timeout,
        _unreachable,
        _respond(500),
        _respond(200, {k: v for k, v in JOB.items() if k != "posted_by"}),
        _respond(200, {**JOB, "source": None}),
    ],
    ids=["timeout", "unreachable", "error", "missing-posted-by", "wrong-type-source"],
)
async def test_job_failures_are_unavailable(handler: Handler) -> None:
    with pytest.raises(JobUnavailableError) as single:
        await _job_client(handler).get_job(JOB_ID)
    _assert_clean(str(single.value))


# --- Candidate lookup contract, single id ------------------------------------------


async def test_candidate_summary_success_sends_one_id() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=LOOKUP["response"])

    outcome = await _candidate_client(handler).get_candidate_summary(KNOWN)
    item = LOOKUP["response"]["items"][0]
    assert outcome == CandidateSummary(
        account_identifier=KNOWN,
        record_id=uuid.UUID(item["record_id"]),
        full_name=item["full_name"],
        lifecycle_state=item["lifecycle_state"],
    )
    assert len(seen) == 1
    assert seen[0].url.path == "/internal/v1/applications/candidates/lookup"
    assert json.loads(seen[0].content) == {"account_identifiers": [str(KNOWN)]}
    assert seen[0].headers["X-Internal-Key"] == "the-key"


async def test_candidate_summary_unknown_is_no_record() -> None:
    body = {"items": [], "not_found": [str(UNKNOWN)]}
    assert await _candidate_client(_respond(200, body)).get_candidate_summary(UNKNOWN) == NoRecord()


@pytest.mark.parametrize(
    "handler",
    [
        _timeout,
        _unreachable,
        _respond(500),
        _respond(401, {"error": {"code": "unauthenticated"}}),
        _respond(200, {"items": [{"account_identifier": str(KNOWN)}]}),
        _respond(200, {"items": "nope"}),
    ],
    ids=["timeout", "unreachable", "error", "key-rejected", "missing-field", "wrong-type"],
)
async def test_candidate_summary_failures_are_unavailable(
    handler: Handler, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        outcome = await _candidate_client(handler).get_candidate_summary(KNOWN)
    assert outcome == Unavailable()
    # The name is never logged, nor the key (NFR 2.2).
    assert "Dana Haddad" not in caplog.text and "the-key" not in caplog.text


# --- HL_Notification_Recipients v1 ---------------------------------------------------


async def test_hl_recipients_success() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=HL)

    recipients = await _identity_client(handler).get_hl_recipients()
    item = HL["recipients"][0]
    assert recipients == [
        Recipient(
            email=item["email"], locale=item["locale"], account_id=uuid.UUID(item["account_id"])
        )
    ]
    assert seen[0].method == "GET" and seen[0].url.path == "/internal/v1/hl-recipients"
    assert seen[0].headers["X-Internal-Api-Key"] == "the-key"
    # The address is not part of the repr, so it never lands in a log line by accident.
    assert item["email"] not in repr(recipients)


async def test_hl_recipients_empty_list() -> None:
    assert await _identity_client(_respond(200, {"recipients": []})).get_hl_recipients() == []


@pytest.mark.parametrize(
    "handler",
    [
        _timeout,
        _unreachable,
        _respond(500),
        _respond(401, HL_401),
        _respond(200, {"recipients": [{"email": "a@example.com"}]}),
        _respond(200, {"recipients": "nope"}),
    ],
    ids=["timeout", "unreachable", "error", "key-rejected", "missing-field", "wrong-type"],
)
async def test_hl_recipients_failures_are_unavailable(
    handler: Handler, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG), pytest.raises(IdentityUnavailableError) as exc_info:
        await _identity_client(handler).get_hl_recipients()
    _assert_clean(str(exc_info.value))
    assert "the-key" not in caplog.text
