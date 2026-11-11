"""Meeting cancel, shared by both roles (one-on-one-scheduling 6.1, 13.5).

Any HL_Admin may cancel; a Candidate only a Meeting of their own record. The
response shape follows the role: MeetingAdmin or MeetingSelf, never one schema
with fields blanked out.
"""

import uuid
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends

from app.api.deps import get_scheduling_service, require_role
from app.schemas.errors import ErrorResponse
from app.schemas.scheduling import MeetingAdmin, MeetingSelf, ReasonIn, meeting_admin, meeting_self
from app.services.scheduling import SchedulingService
from app.services.session import Role, Session

router = APIRouter()

_errors: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 422, 503)
}

admin_or_candidate = require_role(Role.HL_ADMIN, Role.CANDIDATE)


@router.post("/{meeting_id}/cancel", response_model=MeetingAdmin | MeetingSelf, responses=_errors)
async def cancel(
    meeting_id: uuid.UUID,
    body: ReasonIn,
    background: BackgroundTasks,
    session: Session = Depends(admin_or_candidate),  # noqa: B008
    scheduling: SchedulingService = Depends(get_scheduling_service),  # noqa: B008
) -> MeetingAdmin | MeetingSelf:
    result = await scheduling.cancel(session=session, meeting_id=meeting_id, reason=body.reason)
    background.add_task(result.pending.send)
    if session.is_admin:
        bundle = await scheduling.meeting_bundle(result.value, admin=True)
        return meeting_admin(bundle.meeting, bundle.reschedule_requests, bundle.outcome)
    return meeting_self(result.value)
