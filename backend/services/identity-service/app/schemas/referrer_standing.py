"""Referrer_Standing internal contract, v1 (referrers-and-jobs Requirement 5).

No field can carry a credential, token or the Decline_Message (5.7).
"""

import uuid
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ApprovalState, Role

MAX_STANDING_BATCH = 100


class ReferrerStandingRead(BaseModel):
    account_id: uuid.UUID
    role: Role  # always Referrer
    approval_state: ApprovalState | None  # None: a Referrer with no profile (5.4)
    full_name: str | None
    company_name: str | None


class ReferrerStandingBatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_ids: Annotated[list[uuid.UUID], Field(max_length=MAX_STANDING_BATCH)]


class ReferrerStandingBatchRead(BaseModel):
    items: list[ReferrerStandingRead]
    not_found: list[uuid.UUID]  # unknown ids or non-Referrer accounts
