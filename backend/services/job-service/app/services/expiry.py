"""The expiry sweep (referrers-and-jobs Requirement 9, design D1).

Closes every Open or Paused job whose expiry date is before today (UTC) with the
System_Actor and reason ``Expired``: one history row and a revision bump each.
Batches are taken with ``FOR UPDATE SKIP LOCKED``, so several replicas can sweep
at once, and a job already Closed is never selected, so a re-run is a no-op (9.7).
Every step takes ``today`` from the injected clock (9.8).
"""

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.clock import Clock, utc_today
from app.models.enums import SYSTEM_ACTOR_ID, JobStatus
from app.models.job import Job
from app.models.job_status_history import JobStatusHistory
from app.services.job_transitions import ActorKind, decide

logger = logging.getLogger(__name__)

_SWEEPABLE = (JobStatus.OPEN, JobStatus.PAUSED)


class ExpiryService:
    def __init__(
        self, sessionmaker: async_sessionmaker[AsyncSession], clock: Clock, batch_size: int
    ) -> None:
        self._sessionmaker = sessionmaker
        self._clock = clock
        self._batch_size = batch_size

    async def run_once(self) -> int:
        """Close every expired Open or Paused job. Returns the number closed."""
        total = 0
        while True:
            closed = await self._sweep_batch()
            total += closed
            if closed == 0:
                break
        if total:
            logger.info("expiry sweep closed %d job(s)", total)
        return total

    async def _sweep_batch(self) -> int:
        async with self._sessionmaker() as db:
            today = utc_today(self._clock)
            jobs = (
                await db.scalars(
                    select(Job)
                    .where(Job.status.in_(_SWEEPABLE), Job.expiry_date < today)
                    .order_by(Job.expiry_date, Job.id)
                    .limit(self._batch_size)
                    .with_for_update(skip_locked=True, of=Job)
                    .execution_options(populate_existing=True)
                )
            ).all()
            closed = 0
            for job in jobs:
                # Re-check on the locked row.
                if job.status not in _SWEEPABLE or job.expiry_date >= today:
                    continue
                rule = decide(job.status, JobStatus.CLOSED, ActorKind.SYSTEM)
                now = self._clock()
                previous = job.status
                job.status = JobStatus.CLOSED
                job.closed_reason = rule.reason
                job.closed_at = now
                job.revision += 1
                job.updated_at = now
                db.add(
                    JobStatusHistory(
                        job_id=job.id,
                        from_status=previous,
                        to_status=JobStatus.CLOSED,
                        actor_id=SYSTEM_ACTOR_ID,
                        reason=rule.reason,
                        created_at=now,
                    )
                )
                closed += 1
            await db.commit()
            return closed
