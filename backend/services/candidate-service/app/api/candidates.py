from typing import Any

from fastapi import APIRouter, Depends, status

from app.api.candidate_file import get_candidate_file_service
from app.api.deps import get_candidate_service, get_current_session, require_role
from app.schemas.candidate import CandidateProfileIn, CandidateRecordSelf
from app.schemas.candidate_file import CandidateFileSelf
from app.schemas.errors import ErrorResponse
from app.services.candidate_file import CandidateFileService
from app.services.candidates import CandidateService
from app.services.session import Role, Session

router = APIRouter()

_errors: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 422, 503)
}

# Router-level role check; CandidateService re-checks the role independently.
candidate_only = require_role(Role.CANDIDATE)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=CandidateRecordSelf,
    responses=_errors,
)
async def register(
    body: CandidateProfileIn,
    session: Session = Depends(candidate_only),  # noqa: B008
    candidates: CandidateService = Depends(get_candidate_service),  # noqa: B008
) -> CandidateRecordSelf:
    record = await candidates.register(session=session, profile=body)
    return CandidateRecordSelf.model_validate(record)


@router.get("/me", response_model=CandidateRecordSelf, responses=_errors)
async def read_me(
    session: Session = Depends(get_current_session),  # noqa: B008
    candidates: CandidateService = Depends(get_candidate_service),  # noqa: B008
) -> CandidateRecordSelf:
    return CandidateRecordSelf.model_validate(await candidates.read_own(session=session))


@router.put("/me/profile", response_model=CandidateRecordSelf, responses=_errors)
async def update_me(
    body: CandidateProfileIn,
    session: Session = Depends(get_current_session),  # noqa: B008
    candidates: CandidateService = Depends(get_candidate_service),  # noqa: B008
) -> CandidateRecordSelf:
    record = await candidates.update_own_profile(session=session, profile=body)
    return CandidateRecordSelf.model_validate(record)


@router.get("/me/file", response_model=CandidateFileSelf, responses=_errors)
async def read_my_file(
    session: Session = Depends(candidate_only),  # noqa: B008
    files: CandidateFileService = Depends(get_candidate_file_service),  # noqa: B008
) -> CandidateFileSelf:
    # The target is the session's own record; no record id is accepted (3.2).
    return await files.get_self_file(session=session)
