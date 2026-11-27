"""The match worker: runs the background recomputes (Requirement 7).

One task is one change to react to:

* ``candidate_changed``: refresh the candidate's snapshot, then compute their
  result for every open job and their guidance (7.1).
* ``job_changed``: refresh the job's snapshot, then compute the result of every
  eligible candidate for it, and their guidance (7.2).
* ``pair``: one candidate and one job, on an HL_Admin's request (4.8).
* ``timeline_retry``: deliver an override event candidate-service did not take.
* ``insights_refresh``: rebuild Community_Insights (skill-gap-insights 6.2). One is
  scheduled after every finished ``candidate_changed``, ``job_changed`` or
  ``pair`` task, unless one is already pending; a failed refresh rolls back, so
  the last stored counts stay served, and is retried like any task.

Refreshing a snapshot marks the results that used the old inputs Stale; they stay
served, labelled, until the recompute replaces them (7.5). A pair whose inputs
did not change is not computed again (7.7), so a retry repeats only what failed.

A failing computation keeps the last good result, marks it Stale and counts the
failure. One failing pair does not stop the others of the same task. The task is
then retried, after a growing delay, up to ``MATCH_MAX_ATTEMPTS`` times and left
failed after that (7.6).
"""

import asyncio
import contextlib
import logging
import uuid
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.jobs import OPEN_STATUS
from app.models.candidate_snapshot import CandidateSnapshot
from app.models.job_snapshot import JobSnapshot
from app.models.matching_enums import MatchTaskKind, MatchTaskStatus
from app.services.guidance import GuidanceService
from app.services.insights.community import CommunityStatsService
from app.services.matching import MatchService, SnapshotOutOfDate
from app.services.queue import JobQueue
from app.services.shortlist import ShortlistService
from app.services.snapshot import SnapshotSync
from app.services.tasks import ClaimedTask, MatchTaskService

logger = logging.getLogger(__name__)

SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]
# Seconds before the first retry of a failed task; the n-th retry waits n times it.
RETRY_DELAY_SECONDS = 30.0
# Tasks that change Match_Results, so Community_Insights is rebuilt after them.
REFRESH_AFTER = frozenset(
    {MatchTaskKind.CANDIDATE_CHANGED, MatchTaskKind.JOB_CHANGED, MatchTaskKind.PAIR}
)


@dataclass(frozen=True)
class WorkerServices:
    """The services of one task, all bound to the task's database session."""

    sync: SnapshotSync
    matches: MatchService
    guidance: GuidanceService
    shortlist: ShortlistService
    tasks: MatchTaskService
    community: CommunityStatsService


ServicesFactory = Callable[[AsyncSession], WorkerServices]


class ComputationsFailed(Exception):
    """Some computations of a task failed; the task is retried."""


class MatchWorker:
    def __init__(
        self,
        *,
        sessions: SessionFactory,
        services: ServicesFactory,
        queue: JobQueue,
        max_attempts: int,
        retry_delay_seconds: float = RETRY_DELAY_SECONDS,
    ) -> None:
        self._sessions = sessions
        self._services = services
        self._queue = queue
        self._max_attempts = max_attempts
        self._retry_delay = retry_delay_seconds
        self._delayed: set[asyncio.Task[None]] = set()

    async def handle(self, task_id: uuid.UUID) -> None:
        async with self._sessions() as db:
            services = self._services(db)
            task = await services.tasks.claim(task_id)
            if task is None:
                return
            try:
                await self._run(db, services, task)
            except Exception:
                await db.rollback()
                if task.attempts >= self._max_attempts:
                    logger.exception(
                        "match task %s (%s) failed %d times; giving up",
                        task.id,
                        task.kind,
                        task.attempts,
                    )
                    await services.tasks.finish(task.id, MatchTaskStatus.FAILED)
                    # Some pairs of a failed task may still have changed.
                    await self._schedule_refresh(services, task)
                    return
                logger.warning(
                    "match task %s (%s, record %s, job %s) failed on attempt %d; retrying",
                    task.id,
                    task.kind,
                    task.record_id,
                    task.job_id,
                    task.attempts,
                    exc_info=True,
                )
                await services.tasks.finish(task.id, MatchTaskStatus.QUEUED)
                await self._send_later(task.id, self._retry_delay * task.attempts)
                return
            await services.tasks.finish(task.id, MatchTaskStatus.DONE)
            await self._schedule_refresh(services, task)

    @staticmethod
    async def _schedule_refresh(services: WorkerServices, task: ClaimedTask) -> None:
        """One ``INSIGHTS_REFRESH`` after a task that changes results, unless one is pending.

        A refresh that cannot be scheduled now is scheduled by the next reconcile
        pass, so it never fails the task that has already finished (6.2).
        """
        if task.kind not in REFRESH_AFTER:
            return
        try:
            await services.tasks.schedule(kind=MatchTaskKind.INSIGHTS_REFRESH)
        except Exception:
            logger.exception("could not schedule an insights refresh after task %s", task.id)

    async def stop(self) -> None:
        """Drop the retries still waiting; their tasks stay queued and are re-sent
        by the next reconcile pass or start-up."""
        for waiting in list(self._delayed):
            waiting.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await waiting

    async def _send_later(self, task_id: uuid.UUID, delay: float) -> None:
        if delay <= 0:
            await self._queue.enqueue(task_id)
            return

        async def send() -> None:
            await asyncio.sleep(delay)
            await self._queue.enqueue(task_id)

        waiting = asyncio.create_task(send())
        self._delayed.add(waiting)
        waiting.add_done_callback(self._delayed.discard)

    # --- the task kinds -----------------------------------------------------------

    async def _run(self, db: AsyncSession, services: WorkerServices, task: ClaimedTask) -> None:
        failed = 0
        if task.kind is MatchTaskKind.CANDIDATE_CHANGED and task.record_id:
            failed = await self._candidate_changed(db, services, task.record_id)
        elif task.kind is MatchTaskKind.JOB_CHANGED and task.job_id:
            failed = await self._job_changed(db, services, task.job_id)
        elif task.kind is MatchTaskKind.PAIR and task.record_id and task.job_id:
            await services.sync.sync_candidate(task.record_id)
            await services.sync.sync_job(task.job_id)
            failed = await self._pairs(services, [(task.record_id, task.job_id)])
        elif task.kind is MatchTaskKind.TIMELINE_RETRY and task.record_id and task.job_id:
            await services.shortlist.redeliver_override(
                record_id=task.record_id, job_id=task.job_id
            )
        elif task.kind is MatchTaskKind.INSIGHTS_REFRESH:
            await services.community.refresh()
        else:
            logger.warning("match task %s of kind %s has no target; skipped", task.id, task.kind)
        if failed:
            raise ComputationsFailed(f"{failed} computations failed")

    async def _candidate_changed(
        self, db: AsyncSession, services: WorkerServices, record_id: str
    ) -> int:
        snapshot = await services.sync.sync_candidate(record_id)
        if snapshot is None or not snapshot.eligible:
            return 0
        job_ids = (
            await db.scalars(
                select(JobSnapshot.job_id)
                .where(JobSnapshot.status == OPEN_STATUS)
                .order_by(JobSnapshot.job_id)
            )
        ).all()
        failed = await self._pairs(services, [(record_id, job_id) for job_id in job_ids])
        return failed + await self._general_guidance(services, [record_id])

    async def _job_changed(self, db: AsyncSession, services: WorkerServices, job_id: str) -> int:
        before = await self._job_identity(db, job_id)
        await services.sync.sync_job(job_id)
        after = await self._job_identity(db, job_id)
        record_ids = list(
            (
                await db.scalars(
                    select(CandidateSnapshot.record_id)
                    .where(CandidateSnapshot.eligible.is_(True))
                    .order_by(CandidateSnapshot.record_id)
                )
            ).all()
        )
        failed = 0
        if after is not None and after[1] == OPEN_STATUS:
            failed += await self._pairs(services, [(record_id, job_id) for record_id in record_ids])
        if before != after:
            # What open jobs ask for has changed, and with it every general guidance.
            # A recompute an HL_Admin asked for changes neither, and skips this.
            await services.guidance.mark_general_stale()
            failed += await self._general_guidance(services, record_ids)
        return failed

    @staticmethod
    async def _job_identity(db: AsyncSession, job_id: str) -> tuple[int, str] | None:
        row = (
            await db.execute(
                select(JobSnapshot.version, JobSnapshot.status).where(JobSnapshot.job_id == job_id)
            )
        ).first()
        return (row[0], row[1]) if row is not None else None

    async def _pairs(self, services: WorkerServices, pairs: list[tuple[str, str]]) -> int:
        """Compute each pair and its job guidance; the number of failed computations."""
        failed = 0
        for record_id, job_id in pairs:
            try:
                try:
                    await services.matches.compute(record_id=record_id, job_id=job_id)
                except SnapshotOutOfDate:
                    # The notes changed since the snapshot was taken: refresh, once.
                    await services.sync.sync_candidate(record_id)
                    await services.matches.compute(record_id=record_id, job_id=job_id)
            except Exception:
                failed += 1
                logger.exception("match for record %s and job %s failed", record_id, job_id)
                await services.matches.rollback()
                await services.matches.mark_failed(record_id=record_id, job_id=job_id)
                continue
            try:
                await services.guidance.compute(record_id=record_id, job_id=job_id)
            except Exception:
                failed += 1
                logger.exception("guidance for record %s and job %s failed", record_id, job_id)
                await services.matches.rollback()
        return failed

    async def _general_guidance(self, services: WorkerServices, record_ids: list[str]) -> int:
        failed = 0
        for record_id in record_ids:
            try:
                await services.guidance.compute(record_id=record_id, job_id=None)
            except Exception:
                failed += 1
                logger.exception("general guidance for record %s failed", record_id)
                await services.matches.rollback()
        return failed
