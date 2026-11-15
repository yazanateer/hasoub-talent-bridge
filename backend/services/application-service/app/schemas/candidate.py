"""The Candidate representation of an Application (Requirement 7.9).

Separate schemas from the HL_Admin representation, not blanked-out ones: nothing
here carries the candidate account id, the Needs_Attention_Flag, a placement
status, an actor id or the Override indicator (6.5, 12.8). No score anywhere (7.10).
"""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, field_validator

from app.models.enums import ActorKind, ApplicationStatus
from app.schemas.common import JobSummary

__all__ = [
    "ApplicationCandidateRead",
    "ApplyIn",
    "ApplyResult",
    "JobSummary",
    "StatusChangeIn",
    "TimelineCandidateRead",
]


class ApplyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: uuid.UUID


class StatusChangeIn(BaseModel):
    """The only input of a Self_Report or an Override: the target status (4.7).

    ``Stale`` is reachable only by the System_Actor, so it is a validation error
    here (4.5, 5.5).
    """

    model_config = ConfigDict(extra="forbid")

    status: ApplicationStatus

    @field_validator("status")
    @classmethod
    def _not_stale(cls, value: ApplicationStatus) -> ApplicationStatus:
        if value is ApplicationStatus.STALE:
            raise ValueError("Stale cannot be requested.")
        return value


class ApplicationCandidateRead(BaseModel):
    id: uuid.UUID
    job_id: uuid.UUID
    status: ApplicationStatus
    created_at: datetime
    status_changed_at: datetime
    # The statuses the Candidate may report next (the Application_Transition_Table).
    allowed_statuses: list[ApplicationStatus]
    job: JobSummary | None
    job_details_available: bool


class ApplyResult(BaseModel):
    application: ApplicationCandidateRead
    application_link: str
    job_is_open: bool
    created: bool


class TimelineCandidateRead(BaseModel):
    from_status: ApplicationStatus | None
    to_status: ApplicationStatus
    actor_kind: ActorKind
    created_at: datetime
