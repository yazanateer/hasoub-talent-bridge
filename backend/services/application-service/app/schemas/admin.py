"""The HL_Admin representation of an Application (Requirement 7.9).

No admin note, one-on-one write-up or internal assessment is ever obtained from
candidate-service or returned here (12.8). No score anywhere (7.10).
"""

import uuid
from datetime import datetime

from pydantic import BaseModel

from app.models.enums import ActorKind, ApplicationStatus, PlacementStatus
from app.schemas.common import JobSummary


class CandidateSummaryRead(BaseModel):
    record_id: uuid.UUID
    full_name: str
    lifecycle_state: str


class ApplicationAdminListItem(BaseModel):
    id: uuid.UUID
    job_id: uuid.UUID
    candidate_account_id: uuid.UUID
    status: ApplicationStatus
    needs_attention: bool
    created_at: datetime
    status_changed_at: datetime
    submission_marker_at: datetime | None
    job: JobSummary | None
    job_details_available: bool
    candidate: CandidateSummaryRead | None
    candidate_details_available: bool


class AdminApplicationPage(BaseModel):
    items: list[ApplicationAdminListItem]
    next_cursor: str | None
    # Applications matching the filters whose status is an Active_Status; Stale
    # and every terminal status are excluded (7.7, 9.4).
    active_count: int


class TimelineAdminRead(BaseModel):
    from_status: ApplicationStatus | None
    to_status: ApplicationStatus
    actor_id: str
    actor_kind: ActorKind
    is_override: bool
    created_at: datetime


class ApplicationAdminDetail(ApplicationAdminListItem):
    placement_status: PlacementStatus | None
    timeline: list[TimelineAdminRead]
