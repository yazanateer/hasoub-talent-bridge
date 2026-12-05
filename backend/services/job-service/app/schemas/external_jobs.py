"""External_Job_Feed request and response schemas (external-job-feed Requirements 1, 2,
6, 7, 10, 12, 13, 15, 16, 17, 21).

Every response here is HL_Admin-only and is its own schema: no Job, Candidate,
Referrer or public schema gains a field from this module (16.12). Request bodies
reject unknown keys.
"""

import uuid
from datetime import date, datetime
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from app.models.enums import (
    DuplicateOtherKind,
    DuplicateStrength,
    EmploymentType,
    IngestionRunOutcome,
    IngestionTrigger,
    NormalizationStatus,
    Presence,
    Provider,
    RejectionReason,
    ReviewKind,
    ReviewStatus,
    Seniority,
    SourceAuditAction,
    SourceRunOutcome,
)

DisplayName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
SourceIdentifier = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
]
NOTE_MAX = 2_000

# --- companies and sources (Requirements 1, 2) -------------------------------------------


class ExternalCompanyCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: DisplayName


class ExternalCompanyPatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: DisplayName


class ExternalSourceCreateIn(BaseModel):
    """A Provider outside the Provider_Allowlist fails the enum (1.6)."""

    model_config = ConfigDict(extra="forbid")

    provider: Provider
    source_identifier: SourceIdentifier


class ExternalSourcePatchIn(BaseModel):
    """Any change un-Enables the Source until a new approval (1.3)."""

    model_config = ConfigDict(extra="forbid")

    provider: Provider | None = None
    source_identifier: SourceIdentifier | None = None

    @model_validator(mode="after")
    def _at_least_one_field(self) -> Self:
        if self.provider is None and self.source_identifier is None:
            raise ValueError("an edit must change at least one field")
        return self


class SourceApprovalIn(BaseModel):
    """The basis for reading the Source; required and non-blank (2.2)."""

    model_config = ConfigDict(extra="forbid")

    note: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=NOTE_MAX)
    ]


class SourceApprovalOut(BaseModel):
    id: uuid.UUID
    approved_by: uuid.UUID
    note: str
    approved_at: datetime


class SourceAuditEntryOut(BaseModel):
    id: int
    actor_id: uuid.UUID
    action: SourceAuditAction
    changed_fields: list[str]
    created_at: datetime


class LastSourceRunOut(BaseModel):
    id: uuid.UUID
    ingestion_run_id: uuid.UUID
    outcome: SourceRunOutcome
    started_at: datetime
    ended_at: datetime
    error_category: str | None
    error_message: str | None


class ExternalSourceOut(BaseModel):
    id: uuid.UUID
    external_company_id: uuid.UUID
    provider: Provider
    source_identifier: str
    enabled: bool
    min_interval_hours: float
    last_run_at: datetime | None
    created_at: datetime
    updated_at: datetime
    latest_approval: SourceApprovalOut | None
    last_source_run: LastSourceRunOut | None


class ExternalSourceDetailOut(ExternalSourceOut):
    approvals: list[SourceApprovalOut]
    audit: list[SourceAuditEntryOut]


class ExternalCompanyOut(BaseModel):
    id: uuid.UUID
    display_name: str
    created_at: datetime
    updated_at: datetime
    sources: list[ExternalSourceOut]


# --- ingestion runs (Requirements 5, 6, 7) ------------------------------------------------


class IngestionRunTriggerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: uuid.UUID | None = None


class IngestionRunAcceptedOut(BaseModel):
    run_id: uuid.UUID


class ManualTriggerStateOut(BaseModel):
    """Whether the "Run now" control is offered, and the run in progress, if any (6.2, 6.3)."""

    enabled: bool
    active_run_id: uuid.UUID | None


class SourceRunCounts(BaseModel):
    fetched: int
    malformed: int
    new: int
    changed: int
    unchanged: int
    pending_review: int
    missing: int
    expired: int


class SourceRunOut(BaseModel):
    id: uuid.UUID
    external_source_id: uuid.UUID
    external_company_id: uuid.UUID
    external_company: str
    provider: Provider
    outcome: SourceRunOutcome
    started_at: datetime
    ended_at: datetime
    counts: SourceRunCounts
    error_category: str | None
    error_message: str | None


class IngestionRunOut(BaseModel):
    id: uuid.UUID
    trigger: IngestionTrigger
    started_by: uuid.UUID | None
    started_at: datetime
    ended_at: datetime | None
    outcome: IngestionRunOutcome | None


class IngestionRunDetailOut(IngestionRunOut):
    source_runs: list[SourceRunOut]


# --- the Normalized_Job (Requirements 10, 11) ---------------------------------------------


class EvidenceSpanOut(BaseModel):
    start: int
    end: int


class NormalizedFieldOut(BaseModel):
    value: str | None
    evidence: EvidenceSpanOut | None
    confidence: float
    warnings: list[str]


class NormalizedJobFieldsOut(BaseModel):
    """The stored Normalized_Job as the review screen shows it; plain text only (11.9)."""

    title: NormalizedFieldOut
    company: NormalizedFieldOut
    location: NormalizedFieldOut
    workplace_type: NormalizedFieldOut
    employment_type: NormalizedFieldOut
    seniority: NormalizedFieldOut
    description: NormalizedFieldOut
    skills: list[NormalizedFieldOut]
    requirements: list[NormalizedFieldOut]
    preferred_qualifications: list[NormalizedFieldOut]
    closing_date: NormalizedFieldOut
    warnings: list[str]


# --- review queue (Requirements 12, 13, 15, 16, 17) ---------------------------------------


class ReviewItemListOut(BaseModel):
    """One Review_Item row (15.2). No Candidate, Referrer or application data (15.4)."""

    id: uuid.UUID  # the External_Job_Version under review
    external_job_id: uuid.UUID
    title: str
    company: str
    provider: Provider
    location: str
    kind: ReviewKind
    first_seen_at: datetime
    queued_at: datetime
    duplicate_strength: DuplicateStrength | None
    has_warnings: bool


class ReviewCountOut(BaseModel):
    count: int


class NeedsProcessingItemOut(BaseModel):
    """A version whose Normalization is Pending or Failed, kept out of the queue (10.12)."""

    id: uuid.UUID
    external_job_id: uuid.UUID
    title: str
    company: str
    provider: Provider
    normalization_status: NormalizationStatus
    normalization_attempts: int
    needs_manual_retry: bool
    created_at: datetime


class ProvenanceOut(BaseModel):
    """Where the version came from (8.4)."""

    provider: Provider
    external_company_id: uuid.UUID
    external_company: str
    external_source_id: uuid.UUID
    provider_job_key: str
    canonical_source_url: str
    apply_url: str | None
    posted_at: date | None
    updated_at_source: date | None
    first_seen_at: datetime
    last_seen_at: datetime
    ingestion_run_id: uuid.UUID
    source_content_truncated: bool
    source_content_deleted: bool


class DuplicateFlagOut(BaseModel):
    """The other record, its status and the signals that matched (12.5)."""

    id: uuid.UUID
    strength: DuplicateStrength
    other_kind: DuplicateOtherKind
    other_id: uuid.UUID
    other_title: str | None
    other_company: str | None
    other_status: str | None  # its Review_Status, or the Job's status
    signals: list[str]
    confirmed: bool


FieldValue = str | list[str] | None


class FieldDiffOut(BaseModel):
    field: str
    before: FieldValue
    after: FieldValue


class ReviewHistoryEntryOut(BaseModel):
    id: int
    external_job_version_id: uuid.UUID
    actor_id: uuid.UUID
    actor_is_system: bool
    from_status: ReviewStatus | None
    to_status: ReviewStatus
    reason_code: RejectionReason | None
    note: str | None
    changed_fields: list[str] | None
    created_at: datetime


class PreviousRejectionOut(BaseModel):
    reason_code: RejectionReason | None
    note: str | None
    rejected_at: datetime


class ReviewItemDetailOut(BaseModel):
    """Everything an HL_Admin needs to decide (15.3). HL_Admin-only: carries source content."""

    id: uuid.UUID
    external_job_id: uuid.UUID
    review_status: ReviewStatus
    review_kind: ReviewKind | None
    presence: Presence
    normalization_status: NormalizationStatus
    normalized_job: NormalizedJobFieldsOut | None
    source_content: str | None
    provenance: ProvenanceOut
    duplicate_flags: list[DuplicateFlagOut]
    differences_from_last_decision: list[FieldDiffOut]
    differences_from_linked_job: list[FieldDiffOut]
    needs_value: list[str]
    previous_rejection: PreviousRejectionOut | None
    linked_job_id: uuid.UUID | None
    history: list[ReviewHistoryEntryOut]


class ReviewApproveIn(BaseModel):
    """Values the HL_Admin supplies or overrides (16.5, 16.6). Omitted fields come from
    the Normalized_Job; ``confirm_duplicates`` must be true when a Duplicate_Flag exists
    (12.6). Job rules validate the result exactly as for any HL-posted Job (16.8)."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = None
    company_name: str | None = None
    location: str | None = None
    is_remote: bool | None = None
    employment_type: EmploymentType | None = None
    seniority: Seniority | None = None
    description: str | None = None
    required_skills: list[str] | None = None
    nice_to_have_skills: list[str] | None = None
    application_link: str | None = None
    expiry_date: date | None = None
    confirm_duplicates: bool = False


class ReviewRejectIn(BaseModel):
    """A reason code is required (17.2); the note is optional."""

    model_config = ConfigDict(extra="forbid")

    reason_code: RejectionReason
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=NOTE_MAX)] | None = (
        None
    )


class ExternalLinkageOut(BaseModel):
    """The admin job detail's block for a Linked_Job (16.11). HL_Admin-only."""

    canonical_source_url: str
    review_item_id: uuid.UUID
    provider: Provider
    external_company_id: uuid.UUID
    external_company: str
