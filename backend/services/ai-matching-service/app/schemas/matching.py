"""Response shapes of the matching routes (matching-and-scoring).

Candidate-facing (``*Self``) and HL_Admin-facing (``*Admin``) shapes are separate
models, never one shape with fields blanked out (NFR 1.2). A ``*Self`` shape has
no score breakdown, no note, no other candidate's identifier and no position in
a ranking (3.7). No shape carries an internal address or a storage reference
(NFR 1.3).
"""

from collections.abc import Sequence
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.matching_enums import Band

# The Band as it is serialised: "Recommended", "Possible_Fit" or "Stretch".
BandOut = Band


class _Shape(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class EvidenceOut(_Shape):
    """Where a statement rests: a confirmed fact, a profile field or, for an
    HL_Admin only, an AI-usable note."""

    kind: Literal["fact", "profile", "note"]
    key: str
    snippet: str


class StrengthOut(_Shape):
    requirement: str
    severity: Literal["required", "nice_to_have"] = "required"
    evidence: EvidenceOut


class GapOut(_Shape):
    requirement: str
    severity: Literal["required", "nice_to_have"]


class UncertaintyOut(_Shape):
    requirement: str
    severity: Literal["required", "nice_to_have"] = "required"
    evidence: EvidenceOut


class ExplanationSelf(_Shape):
    """The candidate's own explanation, built from the candidate's own data only."""

    reason: str
    strengths: list[StrengthOut]
    gaps: list[GapOut]
    uncertainties: list[UncertaintyOut]


class ExplanationAdmin(ExplanationSelf):
    # The score breakdown, HL_Admin only.
    components: dict[str, float]


class JobSummaryOut(_Shape):
    job_id: str
    title: str
    company_name: str
    location: str | None
    remote: str | None
    status: str


class MatchSelf(_Shape):
    """A candidate's own score for one job."""

    job: JobSummaryOut
    score: int
    band: BandOut
    explanation: ExplanationSelf
    stale: bool
    computed_at: datetime


class MatchAdmin(_Shape):
    """One candidate's score for one job, as an HL_Admin sees it."""

    record_id: str
    full_name: str
    lifecycle_state: str
    score: int
    band: BandOut
    explanation: ExplanationAdmin
    stale: bool
    computed_at: datetime
    # Set on the per-candidate list; absent in a job's ranking.
    job: JobSummaryOut | None = None


class NotConfirmedOut(_Shape):
    """The candidate has no confirmed CV yet, so there is no score (1.9)."""

    status: Literal["cv_not_confirmed"] = "cv_not_confirmed"


class GuidanceItemOut(_Shape):
    """One CV tip: what to do, why it matters, and the field it refers to, if any."""

    priority: int
    title: str
    why: str
    evidence: EvidenceOut | None = None


class CvGuidanceSelf(_Shape):
    """A candidate's own CV_Guidance, general or for one job; at most seven tips."""

    job: JobSummaryOut | None
    items: list[GuidanceItemOut]
    stale: bool


MAX_QUERY_LENGTH = 500


class SearchFiltersIn(BaseModel):
    """Structured search constraints; every one given must hold (5.1)."""

    skills: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(
        default_factory=list, max_length=20
    )
    education: Annotated[str, Field(max_length=200)] | None = None
    location: Annotated[str, Field(max_length=100)] | None = None
    lifecycle_state: Annotated[str, Field(max_length=32)] | None = None
    min_years: Annotated[int, Field(ge=0, le=60)] | None = None
    available: bool | None = None


class SearchIn(BaseModel):
    """An Admin_Search. ``query`` is free text and is only ever treated as data (5.8)."""

    filters: SearchFiltersIn = Field(default_factory=SearchFiltersIn)
    query: Annotated[str, Field(max_length=MAX_QUERY_LENGTH)] | None = None
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=25, ge=1, le=100)


class SearchExplanationOut(_Shape):
    """Why a candidate is in the result: the filters met and the facts that matched."""

    matched_filters: list[str]
    matched_facts: list[EvidenceOut]
    job_band: BandOut | None = None


class SearchHitOut(_Shape):
    record_id: str
    full_name: str
    lifecycle_state: str
    rank_score: float
    explanation: SearchExplanationOut


class SearchResultPageOut(_Shape):
    items: list[SearchHitOut]
    total: int
    intent: Literal["filter", "list", "rank"]
    # True when nothing qualifies; a nearest neighbour is never returned instead (5.7).
    no_match: bool


class ShortlistIn(BaseModel):
    """A Recommendation_Action. ``confirm_below_threshold`` is the soft confirmation (4.4)."""

    record_id: Annotated[str, Field(min_length=1, max_length=64)]
    confirm_below_threshold: bool = False


class ShortlistEntryOut(_Shape):
    record_id: str
    job_id: str
    created_at: datetime
    # True when the entry was made below the Recommended band, after confirmation.
    override: bool = False


class BelowThresholdDetail(BaseModel):
    score: int
    band: BandOut


class BelowThresholdBody(BaseModel):
    code: Literal["below_threshold_confirmation_required"]
    message: str
    detail: BelowThresholdDetail


class BelowThresholdOut(BaseModel):
    """The 409 answered when a below-threshold recommendation is not yet confirmed."""

    error: BelowThresholdBody


def is_self_safe(payload: Any) -> bool:
    """True when a serialised Candidate-facing payload carries no admin-only data.

    Used by tests and by the routers as a last check before a response leaves.
    """
    if isinstance(payload, dict):
        if {"components", "record_id", "full_name", "rank", "position"} & set(payload):
            return False
        if payload.get("kind") == "note":
            return False
        return all(is_self_safe(value) for value in payload.values())
    if isinstance(payload, list):
        return all(is_self_safe(item) for item in payload)
    return True


class UnsafeSelfPayload(RuntimeError):
    """A Candidate-facing payload carried admin-only data; the response is not sent."""


def self_checked[T: BaseModel | Sequence[BaseModel]](payload: T) -> T:
    """Return a Candidate-facing payload after the last privacy check (NFR 1.2).

    The ``*Self`` shapes cannot hold admin-only fields; this guards against a
    future change that lets one through. A failure is a server error, never a
    response with the data in it.
    """
    items = [payload] if isinstance(payload, BaseModel) else payload
    if not all(is_self_safe(item.model_dump(mode="json")) for item in items):
        raise UnsafeSelfPayload("a Candidate-facing payload carried admin-only data")
    return payload


class RecomputeAcceptedOut(BaseModel):
    """202 for a requested recompute: the results marked Stale until the worker is done."""

    accepted: bool = True
    marked: int


class ProfileEventIn(BaseModel):
    """C3: a Candidate confirmed a CV version. Only identifiers travel (NFR 1.3)."""

    record_id: Annotated[str, Field(min_length=1, max_length=64)]
    facts_version_id: Annotated[str, Field(max_length=64)] | None = None
    occurred_at: datetime | None = None


class JobEventIn(BaseModel):
    """C5: a Job was created, edited or closed."""

    job_id: Annotated[str, Field(min_length=1, max_length=64)]
    version: int | None = None
    status: Annotated[str, Field(max_length=32)] | None = None
    occurred_at: datetime | None = None


class EventAcceptedOut(BaseModel):
    accepted: bool = True
