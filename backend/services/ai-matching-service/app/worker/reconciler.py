"""The reconciler: finds what the events missed and schedules it (Requirement 7).

Recomputes are normally triggered by events: a confirmed CV, an edited job. An
event can be lost. On every pass the reconciler asks the owners what changed
since the last pass and schedules a task for each candidate or job whose
identifiers differ from the snapshot here. It also re-queues tasks whose queue
message was lost.

It only schedules. The worker does the refreshing and computing, so the two never
race on the same rows, and the one-pending-task rule keeps a pass from scheduling
what is already under way.

Three things have no event at all, and are caught here:

* AI-usable notes (the owner exposes them on request only): each pass compares
  the notes fingerprint of every snapshot that holds notes, a full pass all.
* A record the owner no longer lists (erased): a full pass schedules it, and the
  worker's refresh then removes it. Jobs are compared in full on every pass, so a job
  that was paused, closed, expired or removed is found within one interval.
* A result left Stale with nothing scheduled to replace it, which happens when a
  recompute was asked for while the same target was being processed: a full pass
  schedules the pair. A pair that already failed ``MATCH_MAX_ATTEMPTS`` times is
  left alone until its inputs change or an HL_Admin asks again (7.6).

Every pass also schedules one Community_Insights refresh, unless one is pending,
so a refresh whose trigger was missed or that failed is caught up within one
interval (skill-gap-insights 6.2).
"""

import asyncio
import contextlib
import logging
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.candidate_profiles import CandidateProfileClient
from app.clients.jobs import OPEN_STATUS, JobClient
from app.clients.notes import NO_NOTES_FINGERPRINT, NotesClient
from app.models.candidate_snapshot import CandidateSnapshot
from app.models.job_snapshot import JobSnapshot
from app.models.match_result import MatchResult
from app.models.matching_enums import MatchTaskKind
from app.services.assistant.gate import purge_old_usage
from app.services.snapshot import DECLINED
from app.services.tasks import MatchTaskService

logger = logging.getLogger(__name__)

SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]
# Every this many passes, everything is compared, not only what changed since.
FULL_PASS_EVERY = 12
# ``since`` reaches this far before the last pass: the owners' clocks are not ours.
OVERLAP = timedelta(seconds=60)


@dataclass(frozen=True)
class ReconcileReport:
    full: bool
    requeued: int = 0
    jobs_scheduled: int = 0
    candidates_scheduled: int = 0
    pairs_scheduled: int = 0
    usage_purged: int = 0
    refresh_scheduled: bool = False


class Reconciler:
    def __init__(
        self,
        *,
        sessions: SessionFactory,
        tasks: Callable[[AsyncSession], MatchTaskService],
        profiles: CandidateProfileClient,
        notes: NotesClient,
        jobs: JobClient,
        interval_seconds: int,
        max_attempts: int,
        clock: Any = lambda: datetime.now(UTC),
    ) -> None:
        self._sessions = sessions
        self._tasks = tasks
        self._profiles = profiles
        self._notes = notes
        self._jobs = jobs
        self._interval = interval_seconds
        self._max_attempts = max_attempts
        self._clock = clock
        self._last_run: datetime | None = None
        self._passes = 0
        self._loop: asyncio.Task[None] | None = None

    async def run_once(self) -> ReconcileReport:
        """One pass. The first pass, and every ``FULL_PASS_EVERY``-th, compares everything."""
        started = self._clock()
        full = self._last_run is None or self._passes % FULL_PASS_EVERY == 0
        since = None if full or self._last_run is None else self._last_run - OVERLAP
        async with self._sessions() as db:
            tasks = self._tasks(db)
            requeued = await tasks.requeue_pending()
            # Jobs first: a new candidate is then scored against jobs already known.
            # Every open job on every pass: job-service's list has no `updated_since`, the
            # set is small, and only the full comparison notices a job that was paused,
            # closed or expired without an event.
            job_ids = await self._changed_jobs(db, since=None, full=True)
            record_ids = await self._changed_candidates(db, since=since, full=full)
            pairs = await self._stale_pairs(db, record_ids, job_ids) if full else []
            jobs_scheduled = candidates_scheduled = pairs_scheduled = 0
            for job_id in sorted(job_ids):
                jobs_scheduled += (
                    await tasks.schedule(kind=MatchTaskKind.JOB_CHANGED, job_id=job_id) is not None
                )
            for record_id in sorted(record_ids):
                candidates_scheduled += (
                    await tasks.schedule(kind=MatchTaskKind.CANDIDATE_CHANGED, record_id=record_id)
                    is not None
                )
            for record_id, job_id in pairs:
                pairs_scheduled += (
                    await tasks.schedule(
                        kind=MatchTaskKind.PAIR, record_id=record_id, job_id=job_id
                    )
                    is not None
                )
            refresh_scheduled = (
                await tasks.schedule(kind=MatchTaskKind.INSIGHTS_REFRESH) is not None
            )
            # The Assistant's daily counts are kept a week (ai-help-assistant 1.2).
            usage_purged = await purge_old_usage(db, now=started)
        # Only a pass that finished moves the mark; a failed one is repeated.
        self._last_run = started
        self._passes += 1
        return ReconcileReport(
            full=full,
            requeued=requeued,
            jobs_scheduled=jobs_scheduled,
            candidates_scheduled=candidates_scheduled,
            pairs_scheduled=pairs_scheduled,
            usage_purged=usage_purged,
            refresh_scheduled=refresh_scheduled,
        )

    async def _changed_candidates(
        self, db: AsyncSession, *, since: datetime | None, full: bool
    ) -> set[str]:
        stored = {
            row.record_id: (
                row.facts_version_id,
                row.lifecycle_state,
                row.eligible,
                row.notes_fingerprint,
            )
            for row in (
                await db.execute(
                    select(
                        CandidateSnapshot.record_id,
                        CandidateSnapshot.facts_version_id,
                        CandidateSnapshot.lifecycle_state,
                        CandidateSnapshot.eligible,
                        CandidateSnapshot.notes_fingerprint,
                    )
                )
            ).all()
        }
        changed: set[str] = set()
        seen: set[str] = set()
        cursor: str | None = None
        while True:
            page = await self._profiles.list_profiles(since=since, cursor=cursor)
            for profile in page.items:
                seen.add(profile.record_id)
                eligible = (
                    profile.lifecycle_state != DECLINED and profile.facts_version_id is not None
                )
                snapshot = stored.get(profile.record_id)
                if snapshot is None or snapshot[:3] != (
                    profile.facts_version_id,
                    profile.lifecycle_state,
                    eligible,
                ):
                    changed.add(profile.record_id)
            cursor = page.next_cursor
            if cursor is None:
                break
        if full:
            # A snapshot the owner no longer lists must be refreshed, which removes it.
            changed |= set(stored) - seen
        for record_id, snapshot in stored.items():
            if record_id in changed:
                continue
            if not full and snapshot[3] == NO_NOTES_FINGERPRINT:
                continue
            notes = await self._notes.ai_usable_notes(record_id)
            if notes.fingerprint != snapshot[3]:
                changed.add(record_id)
        return changed

    async def _changed_jobs(
        self, db: AsyncSession, *, since: datetime | None, full: bool
    ) -> set[str]:
        stored = {
            row.job_id: (row.version, row.status)
            for row in (
                await db.execute(
                    select(JobSnapshot.job_id, JobSnapshot.version, JobSnapshot.status)
                )
            ).all()
        }
        changed: set[str] = set()
        seen: set[str] = set()
        cursor: str | None = None
        while True:
            page = await self._jobs.list_open_jobs(updated_since=since, cursor=cursor)
            for job in page.items:
                seen.add(job.job_id)
                if stored.get(job.job_id) != (job.version, job.status):
                    changed.add(job.job_id)
            cursor = page.next_cursor
            if cursor is None:
                break
        if full:
            # A job stored as Open that is no longer listed was closed or removed.
            changed |= {job_id for job_id, row in stored.items() if row[1] == OPEN_STATUS} - seen
        return changed

    async def _stale_pairs(
        self, db: AsyncSession, record_ids: set[str], job_ids: set[str]
    ) -> list[tuple[str, str]]:
        """Stale results that can be computed and that no task of this pass covers."""
        rows = await db.execute(
            select(MatchResult.record_id, MatchResult.job_id)
            .join(JobSnapshot, JobSnapshot.job_id == MatchResult.job_id)
            .join(CandidateSnapshot, CandidateSnapshot.record_id == MatchResult.record_id)
            .where(
                MatchResult.stale.is_(True),
                MatchResult.failure_count < self._max_attempts,
                JobSnapshot.status == OPEN_STATUS,
                CandidateSnapshot.eligible.is_(True),
            )
            .order_by(MatchResult.record_id, MatchResult.job_id)
        )
        return [
            (record_id, job_id)
            for record_id, job_id in rows.all()
            if record_id not in record_ids and job_id not in job_ids
        ]

    # --- periodic loop ------------------------------------------------------------

    async def start(self) -> None:
        """Run a pass every ``interval_seconds``; an interval of 0 disables it."""
        if self._interval <= 0 or self._loop is not None:
            return
        self._loop = asyncio.create_task(self._run_forever())

    async def _run_forever(self) -> None:
        while True:
            try:
                report = await self.run_once()
                logger.info("reconcile pass: %s", report)
            except Exception:
                # An owner being down must not end the loop; the next pass repeats it.
                logger.exception("reconcile pass failed")
            await asyncio.sleep(self._interval)

    async def stop(self) -> None:
        if self._loop is not None:
            self._loop.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._loop
            self._loop = None
