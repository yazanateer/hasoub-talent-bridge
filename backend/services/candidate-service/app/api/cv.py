"""The candidate's own CV: upload, status, review, corrections, confirmation, retry."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, File, UploadFile, status

from app.api.deps import get_cv_service, require_role
from app.core.config import Settings, get_settings
from app.schemas.cv import (
    ConfirmIn,
    CorrectionsIn,
    CvDocumentSelf,
    CvVersionSelf,
    FileAccessSelf,
    StructuredExtractionSelf,
    document_self,
    extraction_self,
    version_self,
)
from app.schemas.errors import ErrorResponse
from app.services.cv import CvService, UploadedFile
from app.services.session import Role, Session

router = APIRouter()

_errors: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 422, 503)
}

# Router-level role check (10.1); CvService re-checks the role and applies the
# row-level ownership rule independently. 401 always precedes 403 (10.7).
candidate_only = require_role(Role.CANDIDATE)


@router.post(
    "/me/cv",
    status_code=status.HTTP_201_CREATED,
    response_model=CvVersionSelf,
    responses=_errors,
)
async def upload_cv(
    file: UploadFile = File(...),  # noqa: B008
    session: Session = Depends(candidate_only),  # noqa: B008
    cv: CvService = Depends(get_cv_service),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> CvVersionSelf:
    # Read at most one byte past the bound: enough to reject an oversize file
    # without holding all of it.
    data = await file.read(settings.max_cv_file_size + 1)
    version = await cv.upload(session=session, file=UploadedFile(file.filename or "cv", data))
    return version_self(await cv.read_document(session=session), version.id)


@router.get("/me/cv", response_model=CvDocumentSelf, responses=_errors)
async def read_cv(
    session: Session = Depends(candidate_only),  # noqa: B008
    cv: CvService = Depends(get_cv_service),  # noqa: B008
) -> CvDocumentSelf:
    return document_self(await cv.read_document(session=session))


@router.get(
    "/me/cv/versions/{version_id}/extraction",
    response_model=StructuredExtractionSelf,
    responses=_errors,
)
async def read_extraction(
    version_id: uuid.UUID,
    session: Session = Depends(candidate_only),  # noqa: B008
    cv: CvService = Depends(get_cv_service),  # noqa: B008
) -> StructuredExtractionSelf:
    return extraction_self(await cv.read_extraction(session=session, version_id=version_id))


@router.put(
    "/me/cv/versions/{version_id}/corrections", response_model=CvVersionSelf, responses=_errors
)
async def submit_corrections(
    version_id: uuid.UUID,
    body: CorrectionsIn,
    session: Session = Depends(candidate_only),  # noqa: B008
    cv: CvService = Depends(get_cv_service),  # noqa: B008
) -> CvVersionSelf:
    await cv.submit_corrections(
        session=session, version_id=version_id, corrections=body.corrections
    )
    return version_self(await cv.read_document(session=session), version_id)


@router.post(
    "/me/cv/versions/{version_id}/confirm", response_model=CvVersionSelf, responses=_errors
)
async def confirm(
    version_id: uuid.UUID,
    body: ConfirmIn | None = None,
    session: Session = Depends(candidate_only),  # noqa: B008
    cv: CvService = Depends(get_cv_service),  # noqa: B008
) -> CvVersionSelf:
    corrections = body.corrections if body else {}
    await cv.confirm(session=session, version_id=version_id, corrections=corrections)
    return version_self(await cv.read_document(session=session), version_id)


@router.post("/me/cv/versions/{version_id}/retry", response_model=CvVersionSelf, responses=_errors)
async def retry(
    version_id: uuid.UUID,
    session: Session = Depends(candidate_only),  # noqa: B008
    cv: CvService = Depends(get_cv_service),  # noqa: B008
) -> CvVersionSelf:
    await cv.retry(session=session, version_id=version_id)
    return version_self(await cv.read_document(session=session), version_id)


@router.get("/me/cv/versions/{version_id}/file", response_model=FileAccessSelf, responses=_errors)
async def file_url(
    version_id: uuid.UUID,
    session: Session = Depends(candidate_only),  # noqa: B008
    cv: CvService = Depends(get_cv_service),  # noqa: B008
) -> FileAccessSelf:
    access = await cv.file_access(session=session, record_id=None, version_id=version_id)
    return FileAccessSelf(url=access.url, expires_in_seconds=access.expires_in_seconds)
