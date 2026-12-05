"""The Referrer representation of a Forwarded_Request (referral-requests 8).

Separate from the Candidate and HL_Admin schemas (10.6). The only Candidate field
is the full name (A3, 8.14): no email address, phone number, profile, CV, score,
lifecycle state, history entry, actor identifier or HL_Admin identifier.
"""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.models.enums import ReferralStatus


class ReferralResponseIn(BaseModel):
    """The Referrer's answer: the response choice and nothing else (8.12, A4, A7)."""

    model_config = ConfigDict(extra="forbid")

    outcome: Literal["Referred", "Declined"]


class ReferralRequestReferrerRead(BaseModel):
    id: uuid.UUID
    status: ReferralStatus
    forwarded_at: datetime
    job_id: uuid.UUID
    job_title: str | None
    job_company_name: str | None
    job_details_available: bool
    candidate_full_name: str | None
    candidate_details_available: bool


class ReferrerReferralRequestPage(BaseModel):
    items: list[ReferralRequestReferrerRead]
    next_cursor: str | None
    # The Referrer's own Forwarded_Requests matching the filter (8.3).
    total_count: int
