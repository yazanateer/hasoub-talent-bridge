"""The owning Referrer's job representation. No Candidate identifier, name,
contact detail, score or application detail exists here (referrers-and-jobs 11.7)."""

import uuid
from datetime import date, datetime

from pydantic import BaseModel

from app.models.enums import EmploymentType, JobSource, JobStatus, Seniority
from app.models.job import Job
from app.schemas.common import ReferralCountRead, SalaryRange
from app.schemas.job_views import job_field_values
from app.services.job_rules import is_open
from app.services.job_transitions import ActorKind, allowed_targets


class JobReferrerRead(BaseModel):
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
    # The Referrer's personal referral link (A1).
    application_link: str
    source: JobSource
    posted_by: uuid.UUID
    expiry_date: date
    status: JobStatus
    is_open: bool
    revision: int
    created_at: datetime
    updated_at: datetime
    allowed_transitions: list[JobStatus]
    referral_count: ReferralCountRead

    @classmethod
    def from_job(
        cls, job: Job, *, today: date, referral_count: ReferralCountRead
    ) -> "JobReferrerRead":
        return cls(
            **job_field_values(job),
            is_open=is_open(job.status, job.expiry_date, today),
            revision=job.revision,
            created_at=job.created_at,
            updated_at=job.updated_at,
            allowed_transitions=list(allowed_targets(job.status, ActorKind.REFERRER_OWNER)),
            referral_count=referral_count,
        )
