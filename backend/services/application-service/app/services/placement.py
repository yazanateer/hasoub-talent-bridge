"""The worker side of the Placement_Request (applications-external-flow Requirement 10).

When an Application reaches ``Hired`` its ``placement_status`` becomes
``Pending``. This service asks candidate-service to move the Candidate from
``Approved_Active`` to ``Placed`` and records the outcome on the Application:

- placed or already placed: ``Succeeded``;
- conflict (the Candidate cannot be placed): ``Conflict``, visible to an HL_Admin
  and never retried (10.8);
- unavailable, or no candidate record: stays ``Pending``; the sweep retries after
  ``PLACEMENT_RETRY_SECONDS`` (10.5).

The request is safe to repeat: its idempotency key derives from the Application
id and candidate-service answers a repeat with ``already_placed`` (10.6). The
``Hired`` status is never rolled back (10.7), no other Application of the
Candidate is touched (10.11), and no row lock is held across the peer call.
"""

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.clients.candidate import (
    AlreadyPlaced,
    CandidateClient,
    Conflict,
    Placed,
    PlacementRequest,
)
from app.core.clock import Clock
from app.models.application import Application
from app.models.application_timeline import ApplicationTimelineEntry
from app.models.enums import ApplicationStatus, PlacementStatus

logger = logging.getLogger(__name__)


def placement_key(application_id: uuid.UUID) -> str:
    return f"placement:{application_id}"


class PlacementService:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        candidates: CandidateClient,
        clock: Clock,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._candidates = candidates
        self._clock = clock

    async def place(self, application_id: uuid.UUID) -> PlacementStatus | None:
        """Attempt the pending placement of one Application; returns its placement status."""
        async with self._sessionmaker() as db:
            app = await db.get(Application, application_id)
            if app is None:
                return None
            if app.placement_status is not PlacementStatus.PENDING:
                return app.placement_status  # already resolved: nothing to do
            # Who made the Candidate Hired: the actor of the latest move to Hired.
            hired = await db.scalar(
                select(ApplicationTimelineEntry)
                .where(
                    ApplicationTimelineEntry.application_id == application_id,
                    ApplicationTimelineEntry.to_status == ApplicationStatus.HIRED,
                )
                .order_by(ApplicationTimelineEntry.id.desc())
                .limit(1)
            )
            if hired is None:
                return app.placement_status
            request = PlacementRequest(
                account_identifier=app.candidate_account_id,
                application_id=app.id,
                actor_id=hired.actor_id,
                actor_kind=hired.actor_kind.value,
                idempotency_key=placement_key(app.id),
            )

        outcome = await self._candidates.request_placement(request)

        async with self._sessionmaker() as db:
            locked = await db.scalar(
                select(Application)
                .where(Application.id == application_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            if locked is None or locked.placement_status is not PlacementStatus.PENDING:
                await db.rollback()
                return None if locked is None else locked.placement_status
            locked.placement_attempts += 1
            locked.placement_last_attempt_at = self._clock()
            if isinstance(outcome, Placed | AlreadyPlaced):
                locked.placement_status = PlacementStatus.SUCCEEDED
            elif isinstance(outcome, Conflict):
                locked.placement_status = PlacementStatus.CONFLICT
                logger.warning(
                    "placement for application %s rejected: the candidate is %s",
                    application_id,
                    outcome.current_state or "in a state that cannot be placed",
                )
            else:
                logger.warning(
                    "placement for application %s not applied (%s); it will be retried",
                    application_id,
                    type(outcome).__name__,
                )
            status = locked.placement_status
            await db.commit()
            return status
