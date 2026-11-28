"""Admin dashboard reads and the two internal batch contracts
(admin-dashboard-and-analytics design, "Data Models").

No schema here has a field for an admin note, a write-up, an email or a phone
number (requirements 6.8, 7.4). The two contracts carry identifiers, integers
and timestamps only.
"""

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import MAX_BATCH_IDS, ApplicationStatus


class ApplicationAttentionItem(BaseModel):
    """An Application whose status has not changed for the attention threshold."""

    application_id: uuid.UUID
    job_id: uuid.UUID
    candidate_account_id: uuid.UUID
    # From the existing lookups; None when the owning service is unavailable.
    job_title: str | None
    candidate_name: str | None
    status: ApplicationStatus
    days: int


class ApplicationStatusCounts(BaseModel):
    """Applications per status, with Stale apart from the active ones (6.2)."""

    active: dict[ApplicationStatus, int]
    closed: dict[ApplicationStatus, int]
    stale: int


JOB_APPLICATION_COUNTS_SEMANTICS = """\
Job_Application_Count_Contract v1 (admin-dashboard-and-analytics 2.3, 5.2, 5.3).

- `counts` holds one entry per requested job id; a job with no application is
  `{"interested": 0, "submitted": 0}`, never omitted.
- `interested` counts the job's applications whose status is not Stale;
  `submitted` counts, of those, the ones whose submission marker is set.
- The response carries integers only: no candidate, status or name.

Versioning: additive keys are compatible; removing, renaming or retyping a field
requires `/internal/v2/job-application-counts`.
"""

CANDIDATE_ACTIVITY_SEMANTICS = """\
Candidate_Activity_Contract v1 (admin-dashboard-and-analytics 2.2).

- `last_activity` maps an account id to the time of the newest application
  status change the Candidate made themselves (`actor_kind = Candidate`).
- An account without such a change is omitted; changes by HL or the system are
  never activity.
- The response carries identifiers and timestamps only: no status, job or name.

Versioning: additive keys are compatible; removing, renaming or retyping a field
requires `/internal/v2/candidate-activity`.
"""


class JobApplicationCounts(BaseModel):
    """Per Job: applications that are not Stale, and of those the ones submitted."""

    interested: int
    submitted: int


class JobApplicationCountsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=MAX_BATCH_IDS)]


class JobApplicationCountsRead(BaseModel):
    counts: dict[uuid.UUID, JobApplicationCounts]


class CandidateActivityIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=MAX_BATCH_IDS)]


class CandidateActivityRead(BaseModel):
    # Accounts without any status change made by the Candidate are omitted.
    last_activity: dict[uuid.UUID, datetime]
