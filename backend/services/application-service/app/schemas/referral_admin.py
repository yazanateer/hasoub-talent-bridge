"""The HL_Admin representation of a Referral_Request (referral-requests 4.3, 6, 7).

Separate schemas from the Candidate and Referrer ones (6.10, 10.6). No admin note,
one-on-one write-up, internal assessment, suitability score or referral link is
ever obtained or returned here (6.9).
"""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.enums import ReferralActorKind, ReferralStatus


class ReferralAdminActionIn(BaseModel):
    """The body of a forward or decline: empty; any field is rejected (7.12, A4, A7)."""

    model_config = ConfigDict(extra="forbid")


class ReferralRequestAdminListItem(BaseModel):
    id: uuid.UUID
    job_id: uuid.UUID
    candidate_account_id: uuid.UUID
    status: ReferralStatus
    created_at: datetime
    status_changed_at: datetime
    # Job_Read_Contract fields; None with job_details_available = false when it is
    # unavailable or reports no such job (6.8).
    job_title: str | None
    job_company_name: str | None
    job_details_available: bool
    # Candidate_Contract field; marked separately from the Job details (6.8).
    candidate_full_name: str | None
    candidate_details_available: bool


class AdminReferralRequestPage(BaseModel):
    items: list[ReferralRequestAdminListItem]
    next_cursor: str | None
    # Requests matching the filters across all pages, and those of them in
    # Requested (6.4).
    total_count: int
    requested_count: int


class ReferralHistoryAdminRead(BaseModel):
    from_status: ReferralStatus | None
    to_status: ReferralStatus
    actor_account_id: uuid.UUID
    actor_kind: ReferralActorKind
    created_at: datetime


class ReferralRequestAdminDetail(ReferralRequestAdminListItem):
    job_is_open: bool | None
    job_source: str | None
    candidate_record_id: uuid.UUID | None
    candidate_lifecycle_state: str | None
    owning_referrer_account_id: uuid.UUID | None
    forwarded_at: datetime | None
    history: list[ReferralHistoryAdminRead]
