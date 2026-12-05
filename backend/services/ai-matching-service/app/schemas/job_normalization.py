"""The Normalization contract (external-job-feed Requirements 10, 11; design: Normalization
endpoint). ``POST /internal/v1/jobs/normalize``, called by job-service only.

The request carries one External_Job_Version's text and nothing else (18.4). The
response is the Normalized_Job: every field may be null or empty, each non-null
value carries the span of the source it came from, a confidence and warnings.
Removing, renaming or retyping a field requires ``/internal/v2/jobs/normalize``;
adding one is compatible.
"""

import uuid

from pydantic import BaseModel, ConfigDict, Field

SOURCE_CONTENT_MAX = 200_000


class NormalizeJobIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    external_job_version_id: uuid.UUID
    title: str = Field(max_length=500)
    location_text: str = Field(max_length=500)
    source_content: str = Field(max_length=SOURCE_CONTENT_MAX)
    language_hint: str | None = Field(default=None, max_length=16)


class EvidenceSpan(BaseModel):
    """``[start, end)`` of ``NormalizeJobIn.source_content``."""

    start: int = Field(ge=0)
    end: int = Field(ge=0)


class NormalizedField(BaseModel):
    """One possibly-null field with its evidence, confidence and warnings."""

    value: str | None
    evidence: EvidenceSpan | None
    confidence: float = Field(ge=0, le=1)
    warnings: list[str] = []


class NormalizedJobOut(BaseModel):
    title: NormalizedField
    company: NormalizedField
    location: NormalizedField
    workplace_type: NormalizedField  # Remote | Hybrid | Onsite | null
    employment_type: NormalizedField  # Full_Time | Part_Time | Contract | Internship | null
    seniority: NormalizedField  # Junior | Mid | Senior | Lead | null
    description: NormalizedField
    skills: list[NormalizedField]
    requirements: list[NormalizedField]
    preferred_qualifications: list[NormalizedField]
    closing_date: NormalizedField  # ISO date | null
    warnings: list[str] = []  # job-level, e.g. instruction_like_content
