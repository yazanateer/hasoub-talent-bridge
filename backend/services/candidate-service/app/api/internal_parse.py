"""Internal status callback consumed by ai-matching-service (5.5).

Service-to-service only: ai-matching-service reaches it through the
``callback_url`` carried on each parse request. The ``token`` query parameter is
the per-attempt capability minted with that request; without it the call is
refused. Production ingress must not route ``/internal/*`` publicly.
"""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Response, status

from app.api.deps import get_cv_service
from app.schemas.cv import ParseStatusCallbackIn
from app.schemas.errors import ErrorResponse
from app.services.cv import CvService

router = APIRouter()

_errors: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (403, 404, 409, 422)
}


@router.post(
    "/cv-versions/{version_id}/parse-status",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=_errors,
)
async def report_status(
    version_id: uuid.UUID,
    body: ParseStatusCallbackIn,
    token: str,
    cv: CvService = Depends(get_cv_service),  # noqa: B008
) -> Response:
    # Idempotent: a repeated report for an applied (version, status) is a no-op.
    await cv.apply_reported_status(
        version_id=version_id, attempt=body.attempt, status=body.parse_status, token=token
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
