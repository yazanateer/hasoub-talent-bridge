"""HL_Admin read access to any candidate's CV, regardless of owner (10.4)."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends

from app.api.deps import get_cv_service, require_role
from app.schemas.cv import CvDocumentAdmin, FileAccessAdmin, document_admin
from app.schemas.errors import ErrorResponse
from app.services.cv import CvService
from app.services.session import Role, Session

router = APIRouter()

_errors: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (401, 403, 404, 503)
}

# Router-level role check; CvService re-checks HL_Admin independently (10.1).
admin_only = require_role(Role.HL_ADMIN)


@router.get("/candidates/{record_id}/cv", response_model=CvDocumentAdmin, responses=_errors)
async def admin_cv(
    record_id: uuid.UUID,
    session: Session = Depends(admin_only),  # noqa: B008
    cv: CvService = Depends(get_cv_service),  # noqa: B008
) -> CvDocumentAdmin:
    return document_admin(await cv.read_document_admin(session=session, record_id=record_id))


@router.get(
    "/candidates/{record_id}/cv/versions/{version_id}/file",
    response_model=FileAccessAdmin,
    responses=_errors,
)
async def admin_file(
    record_id: uuid.UUID,
    version_id: uuid.UUID,
    session: Session = Depends(admin_only),  # noqa: B008
    cv: CvService = Depends(get_cv_service),  # noqa: B008
) -> FileAccessAdmin:
    access = await cv.file_access(session=session, record_id=record_id, version_id=version_id)
    return FileAccessAdmin(
        url=access.url,
        expires_in_seconds=access.expires_in_seconds,
        record_id=access.record.id,
        original_file_name=access.version.original_file_name,
    )
