"""The authenticated caller, as job-service sees it.

``Role`` mirrors the three values of identity-service's published contract; roles
are never stored here. ``ApprovalState`` likewise mirrors the Referrer_Standing
contract and is never stored.
"""

import enum
import uuid
from dataclasses import dataclass


class Role(enum.StrEnum):
    HL_ADMIN = "HL_Admin"
    CANDIDATE = "Candidate"
    REFERRER = "Referrer"


class ApprovalState(enum.StrEnum):
    PENDING_APPROVAL = "Pending_Approval"
    APPROVED = "Approved"
    DECLINED = "Declined"


@dataclass(frozen=True)
class Session:
    account_id: uuid.UUID
    role: Role


@dataclass(frozen=True)
class ReferrerStanding:
    """Parsed from identity-service's Referrer_Standing contract; never stored."""

    account_id: uuid.UUID
    approval_state: ApprovalState | None
    full_name: str | None
    company_name: str | None
