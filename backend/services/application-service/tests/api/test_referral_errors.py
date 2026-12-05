"""The referral errors in the single error envelope (referral-requests 1.5, 1.7, 1.8,
2.2, 2.3, 10.7)."""

import uuid

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.api.errors import register_error_handlers
from app.services.errors import (
    JobNotOpenForReferral,
    JobNotReferralJob,
    ReferralNotAvailable,
    ReferralRequestActive,
    ReferralRequestAnswered,
    ServiceError,
    TransitionNotPermitted,
)

REQUEST_ID = str(uuid.uuid4())


async def _raise(exc: ServiceError) -> tuple[int, dict[str, object]]:
    app = FastAPI()
    register_error_handlers(app)

    @app.get("/boom")
    async def boom() -> None:
        raise exc

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/boom")
    return response.status_code, response.json()["error"]


@pytest.mark.parametrize(
    ("exc", "status", "code"),
    [
        (JobNotReferralJob(), 409, "job_not_referral"),
        (JobNotOpenForReferral(), 409, "job_not_open"),
        (ReferralNotAvailable(), 403, "referral_not_available"),
    ],
)
async def test_plain_referral_errors(exc: ServiceError, status: int, code: str) -> None:
    got_status, error = await _raise(exc)
    assert got_status == status
    assert error["code"] == code
    assert "current_status" not in error and "request_id" not in error


@pytest.mark.parametrize(
    ("exc", "code", "current"),
    [
        (
            ReferralRequestActive(REQUEST_ID, "Sent_To_Referrer"),
            "referral_request_active",
            "Sent_To_Referrer",
        ),
        (ReferralRequestAnswered(REQUEST_ID, "Declined"), "referral_request_answered", "Declined"),
    ],
)
async def test_existing_request_conflicts_carry_id_and_status(
    exc: ServiceError, code: str, current: str
) -> None:
    status, error = await _raise(exc)
    assert status == 409
    assert error["code"] == code
    assert error["request_id"] == REQUEST_ID
    assert error["current_status"] == current


async def test_transition_conflict_carries_status_but_no_request_id() -> None:
    status, error = await _raise(TransitionNotPermitted("Referred"))
    assert status == 409
    assert error["current_status"] == "Referred"
    assert "request_id" not in error
