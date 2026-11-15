"""A Candidate's own CV_Guidance, general or for one job (matching-and-scoring 3.4, 3.5)."""

from fastapi import APIRouter, Depends

from app.api.deps import get_guidance_service, get_language, require_role
from app.schemas.matching import CvGuidanceSelf, NotConfirmedOut, self_checked
from app.services.guidance import GuidanceService
from app.services.matching import NotConfirmed
from app.services.model_client import Lang
from app.services.session import Role, Session

router = APIRouter(tags=["matching"])


@router.get("/guidance/me", response_model=CvGuidanceSelf | NotConfirmedOut)
async def own_guidance(
    session: Session = Depends(require_role(Role.CANDIDATE)),  # noqa: B008
    language: Lang = Depends(get_language),  # noqa: B008
    guidance: GuidanceService = Depends(get_guidance_service),  # noqa: B008
) -> CvGuidanceSelf | NotConfirmedOut:
    result = await guidance.get_self(session=session, job_id=None, language=language)
    if isinstance(result, NotConfirmed):
        return NotConfirmedOut()
    return self_checked(CvGuidanceSelf.model_validate(result))


@router.get("/guidance/me/jobs/{job_id}", response_model=CvGuidanceSelf | NotConfirmedOut)
async def own_job_guidance(
    job_id: str,
    session: Session = Depends(require_role(Role.CANDIDATE)),  # noqa: B008
    language: Lang = Depends(get_language),  # noqa: B008
    guidance: GuidanceService = Depends(get_guidance_service),  # noqa: B008
) -> CvGuidanceSelf | NotConfirmedOut:
    result = await guidance.get_self(session=session, job_id=job_id, language=language)
    if isinstance(result, NotConfirmed):
        return NotConfirmedOut()
    return self_checked(CvGuidanceSelf.model_validate(result))
