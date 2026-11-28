"""Referral_Count_Contract, v1: the internal read model job-service consumes.

Integers only: no Candidate identifier, name, status or timestamp (11.3). An
additive key is a compatible change; a removal, rename or type change requires
``/internal/v2/referral-counts`` (13.13).
"""

import uuid
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import MAX_BATCH_IDS

CONTRACT_SEMANTICS = """\
Referral_Count_Contract v1.

- `counts` holds one entry per requested job id; a job with no application that
  ever reached `Submitted` is `0`, never omitted.
- A count is the number of applications on the job whose submission marker is
  set. It never decreases.
- The response carries integers only.

Versioning: additive keys are compatible; removing, renaming or retyping a field
requires `/internal/v2/referral-counts`.
"""


class ReferralCountsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=MAX_BATCH_IDS)]


class ReferralCountsRead(BaseModel):
    counts: dict[uuid.UUID, int]


APPLIED_JOBS_SEMANTICS = """\
Applied_Jobs_Contract v1 (job-alerts 1.4).

- `applied` holds one entry per requested account id; an account with no
  application is `[]`, never omitted.
- A job is listed when the account has an application on it in any status,
  Stale and closed statuses (Rejected, Withdrawn, Hired, ...) included.
- The response carries identifiers only: no status, timestamp or name.

Versioning: additive keys are compatible; removing, renaming or retyping a field
requires `/internal/v2/applied-jobs`.
"""


class AppliedJobsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=MAX_BATCH_IDS)]


class AppliedJobsRead(BaseModel):
    applied: dict[uuid.UUID, list[uuid.UUID]]
