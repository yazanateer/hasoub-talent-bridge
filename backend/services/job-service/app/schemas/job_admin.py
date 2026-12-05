"""HL_Admin job representations. No referral count, application count, candidate
data or score field exists here (referrers-and-jobs 13.7, 14.7)."""

import uuid
from collections.abc import Sequence
from datetime import date, datetime

from pydantic import BaseModel

from app.models.enums import (
    SYSTEM_ACTOR_ID,
    EmploymentType,
    JobReason,
    JobSource,
    JobStatus,
    Seniority,
)
from app.models.job import Job
from app.models.job_status_history import JobStatusHistory
from app.schemas.common import SalaryRange
from app.schemas.external_jobs import ExternalLinkageOut
from app.schemas.job_views import job_field_values
from app.services.job_rules import is_open
from app.services.job_transitions import ActorKind, allowed_targets


class JobStatusHistoryEntry(BaseModel):
    id: int
    from_status: JobStatus | None
    to_status: JobStatus
    actor_id: uuid.UUID
    actor_is_system: bool
    reason: JobReason
    created_at: datetime

    @classmethod
    def from_row(cls, row: JobStatusHistory) -> "JobStatusHistoryEntry":
        return cls(
            id=row.id,
            from_status=row.from_status,
            to_status=row.to_status,
            actor_id=row.actor_id,
            actor_is_system=row.actor_id == SYSTEM_ACTOR_ID,
            reason=row.reason,
            created_at=row.created_at,
        )


class ReferrerSummary(BaseModel):
    """The posting Referrer's display name and employer, resolved through identity."""

    full_name: str | None
    company_name: str | None


class JobAdminListItem(BaseModel):
    id: uuid.UUID
    title: str
    company_name: str
    source: JobSource
    status: JobStatus
    is_open: bool
    posted_by: uuid.UUID
    expiry_date: date
    created_at: datetime
    revision: int
    # None for HL_Posted jobs, and for Referral jobs when identity is unavailable (14.4).
    referrer: ReferrerSummary | None

    @classmethod
    def from_job(
        cls, job: Job, *, today: date, referrer: ReferrerSummary | None
    ) -> "JobAdminListItem":
        return cls(
            id=job.id,
            title=job.title,
            company_name=job.company_name,
            source=job.source,
            status=job.status,
            is_open=is_open(job.status, job.expiry_date, today),
            posted_by=job.posted_by,
            expiry_date=job.expiry_date,
            created_at=job.created_at,
            revision=job.revision,
            referrer=referrer,
        )


class JobAdminDetail(BaseModel):
    id: uuid.UUID
    title: str
    company_name: str
    location: str
    is_remote: bool
    employment_type: EmploymentType
    seniority: Seniority
    description: str
    required_skills: list[str]
    nice_to_have_skills: list[str]
    salary: SalaryRange | None
    application_link: str
    source: JobSource
    posted_by: uuid.UUID
    expiry_date: date
    status: JobStatus
    is_open: bool
    revision: int
    created_at: datetime
    updated_at: datetime
    closed_reason: JobReason | None
    closed_at: datetime | None
    allowed_transitions: list[JobStatus]
    history: list[JobStatusHistoryEntry]
    # external-job-feed 16.11: set only for a Linked_Job, in this HL_Admin schema only
    # (16.12); no Candidate, Referrer, public or Job_Read_Contract schema has it.
    external_linkage: ExternalLinkageOut | None = None

    @classmethod
    def from_job(
        cls,
        job: Job,
        *,
        today: date,
        history: Sequence[JobStatusHistory],
        external_linkage: ExternalLinkageOut | None = None,
    ) -> "JobAdminDetail":
        return cls(
            external_linkage=external_linkage,
            **job_field_values(job),
            is_open=is_open(job.status, job.expiry_date, today),
            revision=job.revision,
            created_at=job.created_at,
            updated_at=job.updated_at,
            closed_reason=job.closed_reason,
            closed_at=job.closed_at,
            allowed_transitions=list(allowed_targets(job.status, ActorKind.HL_ADMIN)),
            history=[JobStatusHistoryEntry.from_row(row) for row in history],
        )
