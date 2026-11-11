"""Scheduling data helpers shared with CandidateService.

Plain functions over the session, not SchedulingService methods, so
CandidateService.decline can call them without an import cycle. Callers hold
the candidate record's row lock and commit.
"""

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import SchedulingRequestStatus, TimelineEventType
from app.models.scheduling_request import SchedulingRequest
from app.services.scheduling_rules import OPEN_STATUSES
from app.services.timeline import TimelineService


async def withdraw_open_requests(
    db: AsyncSession, record_id: uuid.UUID, actor: str, at: datetime
) -> list[uuid.UUID]:
    """Withdraw the record's Proposed/Countered request, with one timeline entry each (11.8).

    Returns the withdrawn request ids (at most one, by the open-request index).
    """
    open_requests = (
        await db.scalars(
            select(SchedulingRequest)
            .where(
                SchedulingRequest.record_id == record_id,
                SchedulingRequest.status.in_(OPEN_STATUSES),
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).all()
    timeline = TimelineService(db)
    withdrawn: list[uuid.UUID] = []
    for request in open_requests:
        request.status = SchedulingRequestStatus.WITHDRAWN
        request.updated_at = at
        detail = {"scheduling_request_id": str(request.id)}
        if request.replaces_meeting_id is not None:
            detail["meeting_id"] = str(request.replaces_meeting_id)
        await timeline.append(
            record_id=record_id,
            event_type=TimelineEventType.PROPOSAL_WITHDRAWN,
            from_state=None,
            to_state=None,
            actor_id=actor,
            at=at,
            detail=detail,
        )
        withdrawn.append(request.id)
    return withdrawn
