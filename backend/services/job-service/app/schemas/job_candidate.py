"""The approved Candidate's job representation.

No ``posted_by``, Referrer name, email or employer detail, Job_Status_History,
Referral_Count, audit entry, score, band or explanation exists here
(referrers-and-jobs 15.8, 15.10). A Referral job shows only the
"Referral available" marker (A9).
"""

import uuid
from datetime import date

from pydantic import BaseModel

from app.models.enums import EmploymentType, JobSource, Seniority
from app.models.job import Job
from app.schemas.common import SalaryRange
from app.schemas.job_views import job_field_values


class JobCandidateRead(BaseModel):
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
    expiry_date: date
    referral_available: bool

    @classmethod
    def from_job(cls, job: Job) -> "JobCandidateRead":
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
            nice_to_have_skills=values["nice_to_have_skills"],
            salary=values["salary"],
            application_link=values["application_link"],
            source=values["source"],
            expiry_date=values["expiry_date"],
            referral_available=job.source is JobSource.REFERRAL,
        )
