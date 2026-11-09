"""The parse contract published to candidate-service (cv-upload-and-parsing 5.1, 5.2).

Service-to-service only; production ingress must not route these paths publicly.
"""

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_parse_job_service
from app.schemas.parse import (
    ExtractedFieldOut,
    FieldProvenanceOut,
    ParseAcceptedOut,
    ParseRequestIn,
    StructuredExtractionOut,
)
from app.services.parsing import CvVersionErased, ExtractionNotFound, ParseJobService

router = APIRouter()


@router.post(
    "/parse-jobs",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=ParseAcceptedOut,
    responses={409: {"description": "The CV version was erased."}},
)
async def create_parse_job(
    body: ParseRequestIn,
    parsing: ParseJobService = Depends(get_parse_job_service),  # noqa: B008
) -> ParseAcceptedOut:
    # Idempotent per (cv_version_id, attempt): a repeat returns the same acceptance.
    try:
        job = await parsing.submit(**body.model_dump())
    except CvVersionErased as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, "This CV version was erased.") from exc
    return ParseAcceptedOut(cv_version_id=job.cv_version_id)


@router.get("/cv-versions/{cv_version_id}/extraction", response_model=StructuredExtractionOut)
async def get_extraction(
    cv_version_id: str,
    parsing: ParseJobService = Depends(get_parse_job_service),  # noqa: B008
) -> StructuredExtractionOut:
    try:
        extraction, raw_text = await parsing.get_extraction(cv_version_id)
    except ExtractionNotFound as exc:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "No extraction for this CV version."
        ) from exc
    return StructuredExtractionOut(
        cv_version_id=extraction.cv_version_id,
        fields=[
            ExtractedFieldOut(
                name=field.name,
                value=field.value,
                confidence=field.confidence,
                provenance=FieldProvenanceOut(
                    start=field.provenance_start,
                    end=field.provenance_end,
                    text=raw_text[field.provenance_start : field.provenance_end],
                ),
            )
            for field in extraction.fields
        ],
    )
