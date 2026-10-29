"""The published parse contract consumed by candidate-service (cv-upload-and-parsing)."""

from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field

from app.services.text_extraction import DOCX_TYPE, PDF_TYPE


def _accepted_type(value: str) -> str:
    if value not in (PDF_TYPE, DOCX_TYPE):
        raise ValueError("must be a PDF or DOCX media type")
    return value


class ParseRequestIn(BaseModel):
    cv_version_id: str = Field(min_length=1, max_length=64)
    attempt: int = Field(ge=1)
    # Time-limited presigned-style URL: absolute, or relative to candidate-service.
    file_url: str = Field(min_length=1, max_length=4096)
    file_type: Annotated[str, AfterValidator(_accepted_type)]
    # candidate-service's internal status-callback path (only path and query are used).
    callback_url: str = Field(min_length=1, max_length=4096)


class ParseAcceptedOut(BaseModel):
    cv_version_id: str
    parse_status: Literal["Parsing"] = "Parsing"


class FieldProvenanceOut(BaseModel):
    """Span ``[start, end)`` of the Raw_Extraction and the text it covers (4.4)."""

    start: int
    end: int
    text: str


class ExtractedFieldOut(BaseModel):
    name: str
    value: str
    confidence: float
    provenance: FieldProvenanceOut


class StructuredExtractionOut(BaseModel):
    cv_version_id: str
    fields: list[ExtractedFieldOut]
