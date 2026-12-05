"""The Candidate representation of a Referral_Request (referral-requests 1, 4.4, 5).

Separate schemas from the HL_Admin and Referrer ones, not blanked-out copies
(10.6): nothing here carries the Owning_Referrer, the referral link, the Job's
posted-by value, any HL_Admin identifier or any actor identifier (5.9).
"""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, StrictBool, field_validator

from app.models.enums import ReferralActorKind, ReferralStatus


class ReferralRequestCreateIn(BaseModel):
    """The only input of a request: the Job and the Consent_Acknowledgement (1.10, A4).

    Any other field is a validation error naming it; the consent must be the JSON
    boolean ``true`` (1.9); the Job id must be a valid identifier (1.15).
    """

    model_config = ConfigDict(extra="forbid")

    job_id: uuid.UUID
    consent_acknowledgement: StrictBool

    @field_validator("consent_acknowledgement")
    @classmethod
    def _affirmative(cls, value: bool) -> bool:
        if value is not True:
            raise ValueError("Consent is required to request a referral.")
        return value


class ReferralHistoryCandidateRead(BaseModel):
    """The new status, the actor Role and the time only (4.4)."""

    to_status: ReferralStatus
    actor_kind: ReferralActorKind
    created_at: datetime


class ReferralRequestCandidateRead(BaseModel):
    id: uuid.UUID
    job_id: uuid.UUID
    status: ReferralStatus
    created_at: datetime
    status_changed_at: datetime
    # From the Job_Read_Contract per request, never stored; None with
    # ``job_details_available = false`` when it is unavailable (5.6, 5.7).
    job_title: str | None
    job_company_name: str | None
    job_details_available: bool


class ReferralRequestCandidatePage(BaseModel):
    """The Candidate's own requests: ``total_count`` counts only their own rows (5.2)."""

    items: list[ReferralRequestCandidateRead]
    next_cursor: str | None
    total_count: int
