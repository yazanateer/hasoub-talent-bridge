"""Candidate one-on-one scheduling endpoints (one-on-one-scheduling).

Every response is a *Self schema: no Meeting_Outcome, write-up or other
Internal_Content can be returned from here (2.5, 13.8). The service restricts
the Candidate to their own record (13.3). Notifications run as background tasks
so the response never waits on identity-service or email (3.1).
"""

import uuid
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends

from app.api.deps import get_scheduling_service, require_role
from app.schemas.errors import ErrorResponse
from app.schemas.scheduling import (
    CounterProposalIn,
    MeetingSelf,
    ReasonIn,
    SchedulingRequestSelf,
    SelectSlotIn,
    meeting_self,
    request_self,
)
from app.services.scheduling import RequestBundle, SchedulingService
from app.services.session import Role, Session

router = APIRouter()

_errors: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 422, 503)
}

candidate_only = require_role(Role.CANDIDATE)


def _request(bundle: RequestBundle) -> SchedulingRequestSelf:
    return request_self(
        bundle.request, bundle.meeting.meeting if bundle.meeting else None, bundle.replaces
    )


@router.get("/scheduling-request", response_model=SchedulingRequestSelf, responses=_errors)
async def current_request(
    session: Session = Depends(candidate_only),  # noqa: B008
    scheduling: SchedulingService = Depends(get_scheduling_service),  # noqa: B008
) -> SchedulingRequestSelf:
    """The open request, else the most recent one; 404 when none exists (2.1, 2.7)."""
    return _request(await scheduling.current_for_candidate(session=session))


@router.post(
    "/scheduling-requests/{request_id}/select", response_model=MeetingSelf, responses=_errors
)
async def select_slot(
    request_id: uuid.UUID,
    body: SelectSlotIn,
    background: BackgroundTasks,
    session: Session = Depends(candidate_only),  # noqa: B008
    scheduling: SchedulingService = Depends(get_scheduling_service),  # noqa: B008
) -> MeetingSelf:
    result = await scheduling.select_slot(
        session=session, request_id=request_id, slot_id=body.slot_id
    )
    background.add_task(result.pending.send)
    return meeting_self(result.value)


@router.post(
    "/scheduling-requests/{request_id}/counter-proposal",
    response_model=SchedulingRequestSelf,
    responses=_errors,
)
async def submit_counter(
    request_id: uuid.UUID,
    body: CounterProposalIn,
    background: BackgroundTasks,
    session: Session = Depends(candidate_only),  # noqa: B008
    scheduling: SchedulingService = Depends(get_scheduling_service),  # noqa: B008
) -> SchedulingRequestSelf:
    result = await scheduling.submit_counter(
        session=session, request_id=request_id, slots=body.slots
    )
    background.add_task(result.pending.send)
    return _request(await scheduling.candidate_bundle(result.value))


@router.post(
    "/meetings/{meeting_id}/reschedule-request", response_model=MeetingSelf, responses=_errors
)
async def request_reschedule(
    meeting_id: uuid.UUID,
    body: ReasonIn,
    background: BackgroundTasks,
    session: Session = Depends(candidate_only),  # noqa: B008
    scheduling: SchedulingService = Depends(get_scheduling_service),  # noqa: B008
) -> MeetingSelf:
    result = await scheduling.request_reschedule(
        session=session, meeting_id=meeting_id, reason=body.reason
    )
    background.add_task(result.pending.send)
    return meeting_self(result.value)
