"""MatchTaskService: the queue of background recomputes (Requirement 7).

A ``MatchTask`` row is the unit of work; the queue message carries only its id,
so a redelivered or duplicated message is harmless. A partial unique index
allows one pending task per target, which is what makes a recompute happen at
most once per change of inputs (7.7): a second request for a target that is
already queued or running is dropped.

The local queue lives in memory. After a restart the rows are still there but
the messages are gone, and the index would then block that target for ever, so
``requeue_pending`` puts every waiting task back on the queue; the reconciler
calls it on every pass.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.match_task import MatchTask
from app.models.matching_enums import MatchTaskKind, MatchTaskStatus
from app.services.queue import JobQueue

# A task still "processing" after this long is treated as interrupted (a crash, a
# restart) and queued again. With one consumer a wrong guess is harmless: the
# duplicate message is handled after the running task, which has finished by then.
STUCK_AFTER = timedelta(minutes=10)
_PENDING = text("status IN ('queued', 'processing')")


@dataclass(frozen=True)
class ClaimedTask:
    """A task taken for processing, as plain values (no ORM state to expire)."""

    id: uuid.UUID
    kind: MatchTaskKind
    record_id: str | None
    job_id: str | None
    attempts: int


class MatchTaskService:
    def __init__(
        self, db: AsyncSession, queue: JobQueue, clock: Any = lambda: datetime.now(UTC)
    ) -> None:
        self._db = db
        self._queue = queue
        self._clock = clock

    async def schedule(
        self, *, kind: MatchTaskKind, record_id: str | None = None, job_id: str | None = None
    ) -> uuid.UUID | None:
        """Queue a task; None when one for the same target is already pending."""
        task_id = uuid.uuid4()
        inserted = await self._db.execute(
            insert(MatchTask)
            .values(
                id=task_id,
                kind=kind,
                record_id=record_id,
                job_id=job_id,
                status=MatchTaskStatus.QUEUED,
                attempts=0,
            )
            .on_conflict_do_nothing(
                index_elements=[MatchTask.kind, MatchTask.record_id, MatchTask.job_id],
                index_where=_PENDING,
            )
            .returning(MatchTask.id)
        )
        created = inserted.first() is not None
        await self._db.commit()
        if not created:
            return None
        await self._queue.enqueue(task_id)
        return task_id

    async def enqueue(
        self, *, kind: MatchTaskKind, record_id: str | None, job_id: str | None
    ) -> None:
        """``schedule`` for callers that only need the work to happen (``TaskEnqueuer``)."""
        await self.schedule(kind=kind, record_id=record_id, job_id=job_id)

    async def claim(self, task_id: uuid.UUID) -> ClaimedTask | None:
        """Take a queued task for processing; None when there is nothing to do.

        Only a queued task is taken, so a duplicate delivery of a task that is
        running or finished does nothing. Each claim counts as an attempt.
        """
        task = await self._db.scalar(
            select(MatchTask)
            .where(MatchTask.id == task_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if task is None or task.status is not MatchTaskStatus.QUEUED:
            await self._db.rollback()
            return None
        task.status = MatchTaskStatus.PROCESSING
        task.attempts += 1
        claimed = ClaimedTask(
            id=task.id,
            kind=task.kind,
            record_id=task.record_id,
            job_id=task.job_id,
            attempts=task.attempts,
        )
        await self._db.commit()
        return claimed

    async def finish(self, task_id: uuid.UUID, status: MatchTaskStatus) -> None:
        """Record how an attempt ended: done, failed for good, or queued for a retry."""
        await self._db.execute(
            update(MatchTask).where(MatchTask.id == task_id).values(status=status)
        )
        await self._db.commit()

    async def requeue_pending(self) -> int:
        """Put every waiting task back on the queue; the number re-queued.

        Queued tasks are re-sent (a duplicate message is harmless). A task that
        has been processing for longer than ``STUCK_AFTER`` is treated as
        interrupted and queued again.
        """
        cutoff = self._clock() - STUCK_AFTER
        await self._db.execute(
            update(MatchTask)
            .where(MatchTask.status == MatchTaskStatus.PROCESSING, MatchTask.updated_at < cutoff)
            .values(status=MatchTaskStatus.QUEUED)
        )
        await self._db.commit()
        waiting = await self._db.scalars(
            select(MatchTask.id)
            .where(MatchTask.status == MatchTaskStatus.QUEUED)
            .order_by(MatchTask.created_at, MatchTask.id)
        )
        ids = list(waiting.all())
        for task_id in ids:
            await self._queue.enqueue(task_id)
        return len(ids)
