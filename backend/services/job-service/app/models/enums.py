import enum
import uuid
from collections.abc import Callable
from typing import Any

from sqlalchemy import Enum


class JobStatus(enum.StrEnum):
    OPEN = "Open"
    PAUSED = "Paused"
    CLOSED = "Closed"


class JobSource(enum.StrEnum):
    HL_POSTED = "HL_Posted"
    REFERRAL = "Referral"


class EmploymentType(enum.StrEnum):
    FULL_TIME = "Full_Time"
    PART_TIME = "Part_Time"
    CONTRACT = "Contract"
    INTERNSHIP = "Internship"


class Seniority(enum.StrEnum):
    JUNIOR = "Junior"
    MID = "Mid"
    SENIOR = "Senior"
    LEAD = "Lead"


class JobReason(enum.StrEnum):
    """Reason code on a Job_Status_History entry."""

    CREATED = "Created"
    PAUSED = "Paused"
    RESUMED = "Resumed"
    CLOSED = "Closed"
    EXPIRED = "Expired"


class SkillKind(enum.StrEnum):
    REQUIRED = "required"
    NICE_TO_HAVE = "nice_to_have"


# The actor job-service records for transitions it applies itself (expiry). The
# nil UUID cannot collide with identity's uuid4 account ids.
SYSTEM_ACTOR_ID = uuid.UUID(int=0)

MAX_PAGE_SIZE = 100
DEFAULT_PAGE_SIZE = 20
MAX_BATCH_IDS = 100
MAX_SKILLS = 50
MAX_SKILL_LENGTH = 60


def string_enum(enum_cls: type[enum.StrEnum], length: int) -> Enum:
    """A varchar column holding the enum's values; reads return members.

    No PostgreSQL enum type and no generated constraint: each table declares its
    own named check constraint.
    """
    values: Callable[[Any], list[str]] = lambda e: [m.value for m in e]  # noqa: E731
    return Enum(
        enum_cls,
        native_enum=False,
        create_constraint=False,
        length=length,
        values_callable=values,
    )


def sql_in(enum_cls: type[enum.StrEnum]) -> str:
    return ", ".join(f"'{member.value}'" for member in enum_cls)


# --- external-job-feed ---------------------------------------------------------------


class Provider(enum.StrEnum):
    """The Provider_Allowlist. A value here is only readable when ``app/adapters``
    registers an Adapter for it; adding one needs a code change (Requirement 2.4)."""

    GREENHOUSE = "greenhouse"
    LEVER = "lever"
    ASHBY = "ashby"
    WORKABLE = "workable"
    STRUCTURED_PAGE = "structured_page"
    FIXTURE = "fixture"  # accepted only while APP_ENV=dev (2.7)


class Presence(enum.StrEnum):
    LISTED = "Listed"
    MISSING = "Missing"
    EXPIRED = "Expired"


class NormalizationStatus(enum.StrEnum):
    PENDING = "Pending"
    NORMALIZED = "Normalized"
    FAILED = "Failed"


class ReviewStatus(enum.StrEnum):
    PENDING_REVIEW = "Pending_Review"
    APPROVED = "Approved"
    REJECTED = "Rejected"


class ReviewKind(enum.StrEnum):
    NEW = "new"
    CHANGE = "change"
    CHANGE_OF_REJECTED = "change_of_rejected"


class SourceRunOutcome(enum.StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED_NOT_APPROVED = "skipped_not_approved"
    BLOCKED_URL = "blocked_url"
    BLOCKED_BY_ROBOTS = "blocked_by_robots"
    RATE_LIMITED = "rate_limited"
    ACCESS_DENIED = "access_denied"
    MALFORMED_RESPONSE = "malformed_response"
    SUSPICIOUS = "suspicious"  # succeeded, but under the listed-count floor (7.11)


class IngestionTrigger(enum.StrEnum):
    SCHEDULED = "scheduled"
    MANUAL = "manual"


class IngestionRunOutcome(enum.StrEnum):
    SUCCEEDED = "succeeded"
    PARTIAL = "partial"
    FAILED = "failed"


class RejectionReason(enum.StrEnum):
    NOT_RELEVANT = "not_relevant"
    DUPLICATE = "duplicate"
    LOW_QUALITY = "low_quality"
    OTHER = "other"


class DuplicateStrength(enum.StrEnum):
    STRONG = "strong"
    POSSIBLE = "possible"


class DuplicateOtherKind(enum.StrEnum):
    EXTERNAL_JOB = "external_job"
    JOB = "job"


class SourceAuditAction(enum.StrEnum):
    CREATE = "create"
    EDIT = "edit"
    APPROVE = "approve"
    DISABLE = "disable"
    ENABLE = "enable"
    REMOVE = "remove"
