"""CV request and response shapes (cv-upload-and-parsing).

Candidate-facing (``*Self``) and HL_Admin-facing (``*Admin``) shapes are distinct
models, never one shape with fields blanked out (Requirement 10.6). No shape
carries a storage reference or an internal service address (Requirements 1.8, 3.6):
files are reached only through a time-limited URL in ``FileAccess*``.
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ParseStatus

if TYPE_CHECKING:
    from app.models.cv_version import CvVersion
    from app.services.cv import CvDocumentView, ExtractionView

FieldName = Annotated[str, Field(min_length=1, max_length=100)]
FieldValue = Annotated[str, Field(max_length=2000)]
# Corrections keyed by Extracted_Field name (unique within an extraction).
Corrections = Annotated[dict[FieldName, FieldValue], Field(max_length=200)]


class _CvVersionBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    parse_status: ParseStatus
    original_file_name: str
    detected_file_type: str
    file_size_bytes: int
    uploaded_at: datetime
    is_current: bool
    # Present only while Parsed (retained, unconfirmed corrections; 7.2).
    corrections: dict[str, str] | None
    # Present only once Confirmed (6.6, 6.7).
    confirmed_facts: dict[str, str] | None
    confirmed_at: datetime | None


class CvVersionSelf(_CvVersionBase):
    """The candidate's view of one of their own CV versions."""


class CvVersionAdmin(_CvVersionBase):
    """An HL_Admin's view of any candidate's CV version."""

    document_id: uuid.UUID
    attempt: int
    created_at: datetime


class CvDocumentSelf(BaseModel):
    id: uuid.UUID
    current_version_id: uuid.UUID | None
    # The record's current CV-derived facts: those of the most recent Confirmed
    # version (9.4, 9.5); null until a version is confirmed.
    current_facts: dict[str, str] | None
    # Newest first.
    versions: list[CvVersionSelf]


class CvDocumentAdmin(BaseModel):
    id: uuid.UUID
    record_id: uuid.UUID
    current_version_id: uuid.UUID | None
    current_facts: dict[str, str] | None
    current_facts_version_id: uuid.UUID | None
    versions: list[CvVersionAdmin]
    created_at: datetime


class FieldProvenanceSelf(BaseModel):
    """The span ``[start, end)`` of the extracted text the value came from (7.1)."""

    start: int
    end: int
    text: str


class ExtractedFieldSelf(BaseModel):
    name: str
    value: str
    confidence: float
    provenance: FieldProvenanceSelf
    # The candidate's retained correction for this field, if any (7.2).
    corrected_value: str | None


class StructuredExtractionSelf(BaseModel):
    version_id: uuid.UUID
    fields: list[ExtractedFieldSelf]


class FileAccessSelf(BaseModel):
    """A time-limited URL to the candidate's own Original_File (10.5).

    ``url`` is absolute, or relative to this service's public base path.
    """

    url: str
    expires_in_seconds: int


class FileAccessAdmin(BaseModel):
    """A time-limited URL to any candidate's Original_File (10.4, 10.5)."""

    url: str
    expires_in_seconds: int
    record_id: uuid.UUID
    original_file_name: str


class CorrectionsIn(BaseModel):
    """Corrected values for Extracted_Fields, retained until confirmation (7.2)."""

    corrections: Corrections


class ConfirmIn(BaseModel):
    """Explicit confirmation (7.3).

    The confirmed values are the extracted values with the retained corrections and
    any corrections submitted here applied on top.
    """

    corrections: Corrections = Field(default_factory=dict)


class ParseStatusCallbackIn(BaseModel):
    """Internal status-callback body sent by ai-matching-service (5.5)."""

    attempt: int = Field(ge=1)
    parse_status: Literal[ParseStatus.PARSED, ParseStatus.FAILED]


# --- builders from service views ------------------------------------------------


def _version_fields(view: "CvDocumentView", version: "CvVersion") -> dict[str, object]:
    facts = view.facts.get(version.id)
    confirmed = facts if version.parse_status is ParseStatus.CONFIRMED else None
    return {
        "id": version.id,
        "parse_status": version.parse_status,
        "original_file_name": version.original_file_name,
        "detected_file_type": version.detected_file_type,
        "file_size_bytes": version.file_size_bytes,
        "uploaded_at": version.uploaded_at,
        "is_current": version.id == view.document.current_version_id,
        "corrections": version.corrections,
        "confirmed_facts": confirmed.facts if confirmed else None,
        "confirmed_at": confirmed.confirmed_at if confirmed else None,
    }


def version_self(view: "CvDocumentView", version_id: uuid.UUID) -> CvVersionSelf:
    version = next(v for v in view.versions if v.id == version_id)
    return CvVersionSelf.model_validate(_version_fields(view, version))


def document_self(view: "CvDocumentView") -> CvDocumentSelf:
    return CvDocumentSelf(
        id=view.document.id,
        current_version_id=view.document.current_version_id,
        current_facts=view.current_facts.facts if view.current_facts else None,
        versions=[CvVersionSelf.model_validate(_version_fields(view, v)) for v in view.versions],
    )


def document_admin(view: "CvDocumentView") -> CvDocumentAdmin:
    versions = [
        CvVersionAdmin.model_validate(
            {
                **_version_fields(view, v),
                "document_id": v.document_id,
                "attempt": v.attempt,
                "created_at": v.created_at,
            }
        )
        for v in view.versions
    ]
    return CvDocumentAdmin(
        id=view.document.id,
        record_id=view.record.id,
        current_version_id=view.document.current_version_id,
        current_facts=view.current_facts.facts if view.current_facts else None,
        current_facts_version_id=view.current_facts.version_id if view.current_facts else None,
        versions=versions,
        created_at=view.document.created_at,
    )


def extraction_self(view: "ExtractionView") -> StructuredExtractionSelf:
    return StructuredExtractionSelf(
        version_id=view.version.id,
        fields=[
            ExtractedFieldSelf(
                name=field.name,
                value=field.value,
                confidence=field.confidence,
                provenance=FieldProvenanceSelf(
                    start=field.provenance.start,
                    end=field.provenance.end,
                    text=field.provenance.text,
                ),
                corrected_value=view.corrections.get(field.name),
            )
            for field in view.fields
        ],
    )
