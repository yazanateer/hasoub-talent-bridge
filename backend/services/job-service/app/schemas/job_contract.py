"""Job_Read_Contract, v1: the internal read model other services consume.

Separate from every user-facing representation (referrers-and-jobs 12.9). It
carries ``posted_by`` only as an account id: no Referrer name, email, employer
or approval state (12.8). An additive field is a compatible change; a removal,
rename, type change or enum-value change requires ``/internal/v2``.
"""

import uuid
from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import (
    MAX_BATCH_IDS,
    EmploymentType,
    JobReason,
    JobSource,
    JobStatus,
    Seniority,
)
from app.models.job import Job
from app.schemas.common import SalaryRange
from app.schemas.job_views import job_field_values
from app.services.job_rules import is_open

STATUS_SEMANTICS = """\
Status semantics (Job_Read_Contract v1):

- A Job accepts new Candidate activity only while `is_open` is true.
- `Paused` and `Closed` Jobs do not. A Job returned with `status = Open` and
  `is_open = false` is past its expiry date and awaiting the expiry sweep.
- `Closed` is terminal. A re-posted job is a new Job with a new `id`.
- Jobs are returned in every status, so a consumer holding a reference can always read it.
- `revision` changes whenever any field other than `updated_at` changes; compare
  revisions to detect a changed Job. It does not change when only `is_open` flips
  because time passed.
- `closed_reason` and `closed_at` are set exactly when `status` is `Closed`.

Versioning: additive fields are compatible; removing, renaming or retyping a field,
or changing an enum value, requires `/internal/v2/jobs`.
"""


class JobContractRead(BaseModel):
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
    status: JobStatus
    expiry_date: date
    is_open: bool
    revision: int
    created_at: datetime
    updated_at: datetime
    closed_reason: JobReason | None
    closed_at: datetime | None

    @classmethod
    def from_job(cls, job: Job, *, today: date) -> "JobContractRead":
        closed = job.status is JobStatus.CLOSED
        return cls(
            **job_field_values(job),
            is_open=is_open(job.status, job.expiry_date, today),
            revision=job.revision,
            created_at=job.created_at,
            updated_at=job.updated_at,
            closed_reason=job.closed_reason if closed else None,
            closed_at=job.closed_at if closed else None,
        )


class JobContractBatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ids: Annotated[list[uuid.UUID], Field(max_length=MAX_BATCH_IDS)]


class JobContractBatchRead(BaseModel):
    items: list[JobContractRead]
    not_found: list[uuid.UUID]
