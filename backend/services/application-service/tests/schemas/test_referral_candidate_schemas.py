"""Candidate referral schemas (referral-requests 1.9, 1.10, 1.15, 4.4, 5.9)."""

import uuid

import pytest
from pydantic import ValidationError

from app.schemas.referral_candidate import (
    ReferralHistoryCandidateRead,
    ReferralRequestCandidateRead,
    ReferralRequestCreateIn,
)

JOB = str(uuid.uuid4())


def _fields(exc: ValidationError) -> set[str]:
    return {str(error["loc"][-1]) for error in exc.errors()}


def test_valid_input() -> None:
    body = ReferralRequestCreateIn.model_validate({"job_id": JOB, "consent_acknowledgement": True})
    assert str(body.job_id) == JOB and body.consent_acknowledgement is True


@pytest.mark.parametrize("consent", [False, None, "true", 1, "yes", [True]])
def test_consent_must_be_boolean_true(consent: object) -> None:
    with pytest.raises(ValidationError) as exc_info:
        ReferralRequestCreateIn.model_validate({"job_id": JOB, "consent_acknowledgement": consent})
    assert _fields(exc_info.value) == {"consent_acknowledgement"}


def test_consent_missing() -> None:
    with pytest.raises(ValidationError) as exc_info:
        ReferralRequestCreateIn.model_validate({"job_id": JOB})
    assert _fields(exc_info.value) == {"consent_acknowledgement"}


@pytest.mark.parametrize("job_id", [None, "", "not-a-uuid", 7])
def test_job_id_must_be_a_valid_identifier(job_id: object) -> None:
    with pytest.raises(ValidationError) as exc_info:
        ReferralRequestCreateIn.model_validate({"job_id": job_id, "consent_acknowledgement": True})
    assert _fields(exc_info.value) == {"job_id"}


@pytest.mark.parametrize(
    "extra", ["message", "referrer_account_id", "status", "role", "candidate_account_id"]
)
def test_any_other_field_is_rejected_by_name(extra: str) -> None:
    with pytest.raises(ValidationError) as exc_info:
        ReferralRequestCreateIn.model_validate(
            {"job_id": JOB, "consent_acknowledgement": True, extra: "x"}
        )
    assert _fields(exc_info.value) == {extra}


def test_candidate_shapes_carry_no_restricted_field() -> None:
    forbidden = {
        "owning_referrer_account_id",
        "referral_link",
        "application_link",
        "posted_by",
        "actor_id",
        "actor_account_id",
        "from_status",
        "candidate_account_id",
        "forwarded_at",
    }
    assert not (set(ReferralRequestCandidateRead.model_fields) & forbidden)
    assert set(ReferralHistoryCandidateRead.model_fields) == {
        "to_status",
        "actor_kind",
        "created_at",
    }
