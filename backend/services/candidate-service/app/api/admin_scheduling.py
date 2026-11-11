"""HL_Admin one-on-one scheduling endpoints (one-on-one-scheduling).

Thin: parse, check the role, call the service, return an *Admin schema. The
service re-checks the role (13.1). Notifications are sent after the commit: the
propose endpoint awaits them to report ``notification_delivered`` (1.13); every
other endpoint sends them as a background task.
"""

import uuid
from datetime import date
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, Query, status

from app.api.deps import get_outcome_service, get_scheduling_service, require_role
from app.schemas.errors import ErrorResponse
from app.schemas.scheduling import (
    MeetingAdmin,
    OutcomeIn,
    SchedulingRequestAdmin,
    SelectSlotIn,
    SlotProposalIn,
    meeting_admin,
    request_admin,
)
from app.services.meeting_outcomes import OutcomeService
from app.services.scheduling import MeetingBundle, RequestBundle, SchedulingService
from app.services.scheduling_rules import MAX_UTC_OFFSET_MINUTES, MIN_UTC_OFFSET_MINUTES
from app.services.session import Role, Session

router = APIRouter()

_errors: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 422, 503)
}

# Router-level role check; the services re-check HL_Admin independently (13.1).
admin_only = require_role(Role.HL_ADMIN)


def _meeting(bundle: MeetingBundle) -> MeetingAdmin:
    return meeting_admin(bundle.meeting, bundle.reschedule_requests, bundle.outcome)


def _request(
    bundle: RequestBundle, *, notification_delivered: bool | None = None
) -> SchedulingRequestAdmin:
    return request_admin(
        bundle.request,
        _meeting(bundle.meeting) if bundle.meeting else None,
        notification_delivered=notification_delivered,
    )


@router.post(
    "/candidates/{record_id}/scheduling-requests",
    status_code=status.HTTP_201_CREATED,
    response_model=SchedulingRequestAdmin,
    responses=_errors,
)
async def propose(
    record_id: uuid.UUID,
    body: SlotProposalIn,
    session: Session = Depends(admin_only),  # noqa: B008
    scheduling: SchedulingService = Depends(get_scheduling_service),  # noqa: B008
) -> SchedulingRequestAdmin:
    """Propose 2 to 5 slots; against a confirmed Meeting this is the admin reschedule (5.1)."""
    result = await scheduling.propose(
        session=session, record_id=record_id, slots=body.slots, fmt=body.format
    )
    await result.pending.send()
    return _request(
        await scheduling.admin_bundle(result.value),
        notification_delivered=result.pending.delivered_to("candidate"),
    )


@router.get(
    "/candidates/{record_id}/scheduling-requests",
    response_model=list[SchedulingRequestAdmin],
    responses=_errors,
)
async def history(
    record_id: uuid.UUID,
    session: Session = Depends(admin_only),  # noqa: B008
    scheduling: SchedulingService = Depends(get_scheduling_service),  # noqa: B008
) -> list[SchedulingRequestAdmin]:
    bundles = await scheduling.history_for_admin(session=session, record_id=record_id)
    return [_request(bundle) for bundle in bundles]


@router.post(
    "/scheduling-requests/{request_id}/withdraw",
    response_model=SchedulingRequestAdmin,
    responses=_errors,
)
async def withdraw(
    request_id: uuid.UUID,
    session: Session = Depends(admin_only),  # noqa: B008
    scheduling: SchedulingService = Depends(get_scheduling_service),  # noqa: B008
) -> SchedulingRequestAdmin:
    result = await scheduling.withdraw(session=session, request_id=request_id)
    return _request(await scheduling.admin_bundle(result.value))


@router.post(
    "/scheduling-requests/{request_id}/counter-proposal/accept",
    response_model=MeetingAdmin,
    responses=_errors,
)
async def accept_counter(
    request_id: uuid.UUID,
    body: SelectSlotIn,
    background: BackgroundTasks,
    session: Session = Depends(admin_only),  # noqa: B008
    scheduling: SchedulingService = Depends(get_scheduling_service),  # noqa: B008
) -> MeetingAdmin:
    result = await scheduling.accept_counter(
        session=session, request_id=request_id, slot_id=body.slot_id
    )
    background.add_task(result.pending.send)
    return _meeting(await scheduling.meeting_bundle(result.value, admin=True))


@router.post(
    "/scheduling-requests/{request_id}/counter-proposal/reject",
    response_model=SchedulingRequestAdmin,
    responses=_errors,
)
async def reject_counter(
    request_id: uuid.UUID,
    background: BackgroundTasks,
    session: Session = Depends(admin_only),  # noqa: B008
    scheduling: SchedulingService = Depends(get_scheduling_service),  # noqa: B008
) -> SchedulingRequestAdmin:
    result = await scheduling.reject_counter(session=session, request_id=request_id)
    background.add_task(result.pending.send)
    return _request(await scheduling.admin_bundle(result.value))


# Declared before any /meetings/{meeting_id} route.
@router.get("/meetings/pending-outcome", response_model=list[MeetingAdmin], responses=_errors)
async def pending_outcome(
    session: Session = Depends(admin_only),  # noqa: B008
    outcomes: OutcomeService = Depends(get_outcome_service),  # noqa: B008
) -> list[MeetingAdmin]:
    """Confirmed Meetings that started and await a write-up, oldest first (10.13)."""
    return [_meeting(bundle) for bundle in await outcomes.pending_outcome(session=session)]


@router.get("/meetings", response_model=list[MeetingAdmin], responses=_errors)
async def meetings_on_day(
    day: date,
    utc_offset_minutes: int = Query(
        default=0, ge=MIN_UTC_OFFSET_MINUTES, le=MAX_UTC_OFFSET_MINUTES
    ),
    session: Session = Depends(admin_only),  # noqa: B008
    outcomes: OutcomeService = Depends(get_outcome_service),  # noqa: B008
) -> list[MeetingAdmin]:
    """Meetings starting on ``day`` in the viewer's fixed UTC offset (10.14)."""
    bundles = await outcomes.meetings_on_day(
        session=session, day=day, utc_offset_minutes=utc_offset_minutes
    )
    return [_meeting(bundle) for bundle in bundles]


@router.post("/meetings/{meeting_id}/outcome", response_model=MeetingAdmin, responses=_errors)
async def record_outcome(
    meeting_id: uuid.UUID,
    body: OutcomeIn,
    session: Session = Depends(admin_only),  # noqa: B008
    outcomes: OutcomeService = Depends(get_outcome_service),  # noqa: B008
) -> MeetingAdmin:
    result = await outcomes.record(
        session=session,
        meeting_id=meeting_id,
        decision=body.decision,
        write_up=body.write_up,
        decline_message=body.decline_message,
    )
    return _meeting(await outcomes.outcome_bundle(result.value))
