"""The worker: handles the two kinds of work that call another system.

Both are idempotent and re-verify the Application row, so a duplicated,
redelivered or stale item does nothing (NFR 1.1). No row lock is held across a
peer call: the peers are called first, then the row is locked and re-verified
before the outcome is recorded.
"""

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.clients.identity import ContactNotFoundError, IdentityClient, IdentityUnavailableError
from app.clients.job import JobClient, JobUnavailableError
from app.core.clock import Clock
from app.models.application import Application
from app.models.enums import ApplicationStatus
from app.services.notifications import NudgeNotifier, NudgeOutcome
from app.services.placement import PlacementService
from app.worker.queue import WorkItem, WorkKind

logger = logging.getLogger(__name__)


def _nudge_due(app: Application | None, cycle: int) -> bool:
    """Still Submitted, in the same Nudge_Cycle, with no nudge recorded (8.4, 8.11)."""
    return (
        app is not None
        and app.status is ApplicationStatus.SUBMITTED
        and app.nudge_cycle == cycle
        and app.nudge_email_sent_at is None
    )


class WorkHandler:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        jobs: JobClient,
        identity: IdentityClient,
        notifier: NudgeNotifier,
        placement: PlacementService,
        clock: Clock,
        nudge_max_attempts: int,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._jobs = jobs
        self._identity = identity
        self._notifier = notifier
        self._placement = placement
        self._clock = clock
        self._nudge_max_attempts = nudge_max_attempts

    async def handle(self, item: WorkItem) -> None:
        if item.kind is WorkKind.NUDGE_EMAIL:
            await self._nudge_email(item.application_id, item.cycle)
        elif item.kind is WorkKind.PLACEMENT:
            await self._placement.place(item.application_id)

    async def _nudge_email(self, application_id: uuid.UUID, cycle: int) -> None:
        async with self._sessionmaker() as db:
            app = await db.get(Application, application_id)
            if app is None or not _nudge_due(app, cycle):
                return
            if app.nudge_email_attempts >= self._nudge_max_attempts:
                return
            job_id, account_id = app.job_id, app.candidate_account_id

        outcome = await self._send(application_id, cycle, job_id, account_id)
        if not outcome.sent and not outcome.attempted:
            return  # nothing was attempted now; a later sweep retries

        async with self._sessionmaker() as db:
            locked = await db.scalar(
                select(Application)
                .where(Application.id == application_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            if not _nudge_due(locked, cycle):
                await db.rollback()
                return
            assert locked is not None
            if outcome.sent:
                locked.nudge_email_sent_at = self._clock()
            else:
                # Left unrecorded as sent, so a later sweep retries it (8.10).
                locked.nudge_email_attempts += 1
                if locked.nudge_email_attempts >= self._nudge_max_attempts:
                    logger.error(
                        "nudge email for application %s, cycle %d gave up after %d attempts",
                        application_id,
                        cycle,
                        locked.nudge_email_attempts,
                    )
            await db.commit()

    async def _send(
        self, application_id: uuid.UUID, cycle: int, job_id: uuid.UUID, account_id: uuid.UUID
    ) -> NudgeOutcome:
        """Job and contact lookups, then the notifier. Any failure is a failed attempt."""
        failed = NudgeOutcome(sent=False)
        try:
            job = await self._jobs.get_job(job_id)
        except JobUnavailableError:
            logger.warning("nudge for application %s: job details unavailable", application_id)
            return failed
        if job is None:
            logger.warning("nudge for application %s: the job no longer exists", application_id)
            return failed
        try:
            recipient = await self._identity.get_contact(account_id)
        except (ContactNotFoundError, IdentityUnavailableError) as exc:
            logger.warning(
                "nudge for application %s: contact not resolved (%s)",
                application_id,
                type(exc).__name__,
            )
            return failed
        try:
            return await self._notifier.send_nudge(
                application_id=application_id,
                cycle=cycle,
                recipient=recipient,
                job_title=job.title,
                company_name=job.company_name,
            )
        except Exception as exc:
            # Never the message or the address: the exception type only (NFR 2.3).
            logger.warning(
                "nudge for application %s: notifier raised %s", application_id, type(exc).__name__
            )
            return failed
