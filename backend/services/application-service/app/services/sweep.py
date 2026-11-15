"""The Stale_Sweep (applications-external-flow Requirements 8 and 9).

One run, in this order, so that several elapsed thresholds are applied once each
in ascending order and a row past the third threshold never gets the first
threshold's email in the same run (8.6, 8.7):

1. **Stale.** ``Submitted`` rows past the third threshold move to ``Stale`` with
   the System_Actor, through the same transition function as every other change.
2. **Flag.** ``Submitted`` rows past the second threshold get the
   Needs_Attention_Flag.
3. **Emails.** ``Submitted`` rows past the first threshold with no recorded nudge
   are handed to the worker.
4. **Placements.** Applications whose Placement_Request is still pending are
   handed to the worker.

Steps 1 and 2 are pure database updates under row locks taken with
``FOR UPDATE SKIP LOCKED`` in bounded batches, each committed on its own, so
several replicas can sweep at once and no transaction spans the result set
(NFR 3.2). Every row is re-checked on the locked row, so a repeated or concurrent
run is a no-op (8.4, NFR 1.1). Steps 3 and 4 only read and enqueue: the worker
re-verifies each item. A failure on one row is logged and skipped (NFR 1.3).
The current time comes from the injected clock (8.13).
"""

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import ColumnElement, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.clock import Clock
from app.models.application import Application
from app.models.enums import ApplicationStatus, PlacementStatus
from app.services.applications import apply_transition
from app.services.nudges import DueActions, Thresholds, due_actions
from app.services.session import Actor
from app.worker.queue import Enqueue, WorkItem, WorkKind

logger = logging.getLogger(__name__)

# Applies one change to a locked row; returns whether anything changed.
_Change = Callable[[AsyncSession, Application], bool]


@dataclass(frozen=True)
class SweepResult:
    staled: int = 0
    flagged: int = 0
    emails_enqueued: int = 0
    placements_enqueued: int = 0


class SweepService:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        clock: Clock,
        thresholds: Thresholds,
        batch_size: int,
        enqueue: Enqueue,
        nudge_max_attempts: int,
        placement_retry: timedelta,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._clock = clock
        self._thresholds = thresholds
        self._batch_size = batch_size
        self._enqueue = enqueue
        self._nudge_max_attempts = nudge_max_attempts
        self._placement_retry = placement_retry

    async def run_once(self) -> SweepResult:
        now = self._clock()
        result = SweepResult(
            staled=await self._stale(now),
            flagged=await self._flag(now),
            emails_enqueued=await self._enqueue_emails(now),
            placements_enqueued=await self._enqueue_placements(now),
        )
        if result != SweepResult():
            logger.info(
                "stale sweep: %d staled, %d flagged, %d nudge email(s) and %d placement(s) queued",
                result.staled,
                result.flagged,
                result.emails_enqueued,
                result.placements_enqueued,
            )
        return result

    # --- 1. Stale ---------------------------------------------------------------

    async def _stale(self, now: datetime) -> int:
        def stale(db: AsyncSession, app: Application) -> bool:
            if not self._due(app, now).stale:
                return False  # no longer Submitted, or in a newer cycle (9.3)
            return apply_transition(db, app, ApplicationStatus.STALE, Actor.system(), now=now)

        return await self._update_batches(
            Application.cycle_started_at <= now - self._thresholds.stale_after, stale
        )

    # --- 2. Needs_Attention_Flag ------------------------------------------------

    async def _flag(self, now: datetime) -> int:
        def flag(_: AsyncSession, app: Application) -> bool:
            if app.needs_attention_since is not None or not self._due(app, now).attention:
                return False
            app.needs_attention_since = now
            return True

        return await self._update_batches(
            (Application.cycle_started_at <= now - self._thresholds.attention_after)
            & Application.needs_attention_since.is_(None),
            flag,
        )

    def _due(self, app: Application, now: datetime) -> DueActions:
        """Re-check on the locked row: still Submitted, in a cycle that is old enough."""
        if app.status is not ApplicationStatus.SUBMITTED or app.cycle_started_at is None:
            return _NOTHING_DUE
        return due_actions(now, app.cycle_started_at, self._thresholds)

    async def _update_batches(self, due: ColumnElement[bool], change: _Change) -> int:
        """Lock due ``Submitted`` rows batch by batch, apply ``change``, commit each batch."""
        total = 0
        failed: list[uuid.UUID] = []
        while True:
            async with self._sessionmaker() as db:
                query = (
                    select(Application)
                    .where(Application.status == ApplicationStatus.SUBMITTED, due)
                    .order_by(Application.cycle_started_at, Application.id)
                    .limit(self._batch_size)
                    .with_for_update(skip_locked=True, of=Application)
                    .execution_options(populate_existing=True)
                )
                if failed:
                    query = query.where(Application.id.not_in(failed))
                rows = (await db.scalars(query)).all()
                if not rows:
                    await db.rollback()
                    return total
                for app in rows:
                    app_id = app.id
                    try:
                        async with db.begin_nested():
                            if change(db, app):
                                await db.flush()
                                total += 1
                    except Exception:
                        # One row never stops the run; it is left out of later batches.
                        failed.append(app_id)
                        logger.exception("stale sweep failed for application %s", app_id)
                await db.commit()

    # --- 3 and 4. Work for the queue ---------------------------------------------

    async def _enqueue_emails(self, now: datetime) -> int:
        due = (
            (Application.status == ApplicationStatus.SUBMITTED)
            & (Application.cycle_started_at <= now - self._thresholds.email_after)
            & Application.nudge_email_sent_at.is_(None)
            & (Application.nudge_email_attempts < self._nudge_max_attempts)
        )
        return await self._enqueue_due(due, WorkKind.NUDGE_EMAIL)

    async def _enqueue_placements(self, now: datetime) -> int:
        due = (Application.placement_status == PlacementStatus.PENDING) & (
            Application.placement_last_attempt_at.is_(None)
            | (Application.placement_last_attempt_at <= now - self._placement_retry)
        )
        return await self._enqueue_due(due, WorkKind.PLACEMENT)

    async def _enqueue_due(self, due: ColumnElement[bool], kind: WorkKind) -> int:
        """Read due rows in id order, in bounded pages, and enqueue one item each."""
        total = 0
        after: uuid.UUID | None = None
        while True:
            async with self._sessionmaker() as db:
                query = (
                    select(Application.id, Application.nudge_cycle)
                    .where(due)
                    .order_by(Application.id)
                    .limit(self._batch_size)
                )
                if after is not None:
                    query = query.where(Application.id > after)
                rows = (await db.execute(query)).all()
            if not rows:
                return total
            for application_id, cycle in rows:
                item = WorkItem(kind, application_id, cycle if kind is WorkKind.NUDGE_EMAIL else 0)
                try:
                    await self._enqueue(item)
                    total += 1
                except Exception:
                    logger.exception(
                        "could not enqueue %s for application %s", kind.value, application_id
                    )
            after = rows[-1][0]


_NOTHING_DUE = DueActions(email=False, attention=False, stale=False)
