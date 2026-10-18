import uuid
from typing import Any

from fastapi import APIRouter, Depends

from app.api.deps import get_candidate_service, require_role
from app.schemas.candidate import CandidateRecordAdmin, DeclineIn
from app.schemas.errors import ErrorResponse
from app.schemas.timeline import TimelineEntryAdmin
from app.services.candidates import CandidateService
from app.services.session import Role, Session

router = APIRouter()

_errors: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 422, 503)
}

# Router-level role check; CandidateService re-checks HL_Admin independently (9.1).
admin_only = require_role(Role.HL_ADMIN)


@router.get("/review-queue", response_model=list[CandidateRecordAdmin], responses=_errors)
async def review_queue(
    session: Session = Depends(admin_only),  # noqa: B008
    candidates: CandidateService = Depends(get_candidate_service),  # noqa: B008
) -> list[CandidateRecordAdmin]:
    records = await candidates.list_review_queue(session=session)
    return [CandidateRecordAdmin.model_validate(record) for record in records]


@router.get("/candidates/{record_id}", response_model=CandidateRecordAdmin, responses=_errors)
async def get_record(
    record_id: uuid.UUID,
    session: Session = Depends(admin_only),  # noqa: B008
    candidates: CandidateService = Depends(get_candidate_service),  # noqa: B008
) -> CandidateRecordAdmin:
    record = await candidates.get_record_admin(session=session, record_id=record_id)
    return CandidateRecordAdmin.model_validate(record)


@router.post(
    "/candidates/{record_id}/review", response_model=CandidateRecordAdmin, responses=_errors
)
async def move_to_review(
    record_id: uuid.UUID,
    session: Session = Depends(admin_only),  # noqa: B008
    candidates: CandidateService = Depends(get_candidate_service),  # noqa: B008
) -> CandidateRecordAdmin:
    record = await candidates.move_to_review(session=session, record_id=record_id)
    return CandidateRecordAdmin.model_validate(record)


@router.post(
    "/candidates/{record_id}/approve", response_model=CandidateRecordAdmin, responses=_errors
)
async def approve(
    record_id: uuid.UUID,
    session: Session = Depends(admin_only),  # noqa: B008
    candidates: CandidateService = Depends(get_candidate_service),  # noqa: B008
) -> CandidateRecordAdmin:
    record = await candidates.approve(session=session, record_id=record_id)
    return CandidateRecordAdmin.model_validate(record)


@router.post(
    "/candidates/{record_id}/decline", response_model=CandidateRecordAdmin, responses=_errors
)
async def decline(
    record_id: uuid.UUID,
    body: DeclineIn,
    session: Session = Depends(admin_only),  # noqa: B008
    candidates: CandidateService = Depends(get_candidate_service),  # noqa: B008
) -> CandidateRecordAdmin:
    record = await candidates.decline(session=session, record_id=record_id, message=body.message)
    return CandidateRecordAdmin.model_validate(record)


@router.get(
    "/candidates/{record_id}/timeline",
    response_model=list[TimelineEntryAdmin],
    responses=_errors,
)
async def timeline(
    record_id: uuid.UUID,
    session: Session = Depends(admin_only),  # noqa: B008
    candidates: CandidateService = Depends(get_candidate_service),  # noqa: B008
) -> list[TimelineEntryAdmin]:
    entries = await candidates.get_timeline(session=session, record_id=record_id)
    return [TimelineEntryAdmin.model_validate(entry) for entry in entries]
