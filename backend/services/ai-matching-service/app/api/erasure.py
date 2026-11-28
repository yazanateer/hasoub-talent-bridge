"""Artifact erasure for candidate-service (candidate-file-and-admin-notes 13.5).

Service-to-service only; production ingress must not route this path publicly.
"""

from fastapi import APIRouter, Depends

from app.api.deps import get_artifact_erasure_service
from app.schemas.erasure import ErasureAckOut, ErasureRequestIn
from app.services.erasure import ArtifactErasureService

router = APIRouter()


@router.post("/erasure-requests", response_model=ErasureAckOut)
async def erase_artifacts(
    body: ErasureRequestIn,
    erasure: ArtifactErasureService = Depends(get_artifact_erasure_service),  # noqa: B008
) -> ErasureAckOut:
    # Idempotent: a repeat with the same ids returns 200 and the same body.
    erased = await erasure.erase(
        cv_version_ids=body.cv_version_ids, account_identifier=body.account_identifier
    )
    return ErasureAckOut(erasure_id=body.erasure_id, erased_cv_version_ids=erased)
