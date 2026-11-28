"""The public job representations (public-job-board 4.1, 4.2).

Read by anyone without a session, so each schema carries only the Public_Job_Fields.
There is no field for the application link (for a Referral job that is the
referral link), salary, nice-to-have skills, source, poster, status, revision,
history or any count. Separate schemas, never a staff schema with fields blanked.
"""

import uuid
from datetime import date

from pydantic import BaseModel

from app.models.enums import EmploymentType, JobSource, Seniority
from app.models.job import Job
from app.schemas.job_views import job_field_values


class JobPublicListItem(BaseModel):
    """One card on the Public_Job_Board."""

    id: uuid.UUID
    title: str
    company_name: str
    location: str
    is_remote: bool
    seniority: Seniority
    expiry_date: date
    referral_available: bool

    @classmethod
    def from_job(cls, job: Job) -> "JobPublicListItem":
        return cls(
            id=job.id,
            title=job.title,
            company_name=job.company_name,
            location=job.location,
            is_remote=job.is_remote,
            seniority=job.seniority,
            expiry_date=job.expiry_date,
            referral_available=job.source is JobSource.REFERRAL,
        )


class JobPublicRead(BaseModel):
    """One Open_Job on its Public_Job_Page."""

    id: uuid.UUID
    title: str
    company_name: str
    location: str
    is_remote: bool
    employment_type: EmploymentType
    seniority: Seniority
    description: str
    required_skills: list[str]
    expiry_date: date
    referral_available: bool

    @classmethod
    def from_job(cls, job: Job) -> "JobPublicRead":
        values = job_field_values(job)
        return cls(
            id=values["id"],
            title=values["title"],
            company_name=values["company_name"],
            location=values["location"],
            is_remote=values["is_remote"],
            employment_type=values["employment_type"],
            seniority=values["seniority"],
            description=values["description"],
            required_skills=values["required_skills"],
            expiry_date=values["expiry_date"],
            referral_available=values["source"] is JobSource.REFERRAL,
        )
