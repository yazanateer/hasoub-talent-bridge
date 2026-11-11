"""Reminder persistence and dispatch.

A Reminder row is planned per party when a Meeting is confirmed or moved, in
the same transaction (``plan_in_session`` / ``cancel_pending_in_session``). The
dispatcher claims due rows (``Pending -> Dispatching``, committed) before
sending, decides again against the current Meeting and record, sends through
the SchedulingNotifier, and records ``Sent``, ``Failed`` or ``Skipped``. A
claimed row is never sent twice and a failed send is never retried (8.3, 8.10).
Reminders append no timeline entry (12.6).
"""

import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Protocol

from sqlalchemy import exists, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.clock import Clock, utcnow
from app.models.candidate_record import CandidateRecord
from app.models.enums import ReminderParty, ReminderStatus
from app.models.meeting import Meeting, MeetingOutcome
from app.models.meeting_reminder import MeetingReminder
from app.services.reminder_rules import (
    DispatchDecision,
    ReminderPlan,
    ReminderRowView,
    decide_dispatch,
)
from app.services.scheduling_notifications import (
    NotificationIntent,
    NotificationKind,
    SchedulingNotifier,
    counterparty_for,
    link_for,
    meeting_data,
)
from app.services.scheduling_rules import MeetingView, Recipient, RecordView
from app.services.slots import SlotValue

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ReminderClaim:
    """A claimed row with a snapshot of its Meeting and candidate record."""

    row: ReminderRowView
    meeting: MeetingView
    record: RecordView
    candidate_full_name: str
    format_detail: str


class ReminderStore(Protocol):
    async def claim_due(self, *, now: datetime, limit: int) -> list[ReminderClaim]:
        """Atomically move due Pending rows to Dispatching; safe under concurrent callers."""
        ...

    async def finish(self, row_id: uuid.UUID, status: ReminderStatus) -> None: ...

    async def plan(self, plans: Sequence[ReminderPlan]) -> None: ...

    async def cancel_pending(self, meeting_id: uuid.UUID) -> None: ...


# Session-level helpers, called inside the scheduling action's transaction.


async def plan_in_session(db: AsyncSession, plans: Sequence[ReminderPlan], now: datetime) -> None:
    """Insert one Pending row per plan.

    A row for the same (meeting, start, party) that was Cancelled (the Meeting
    moved away and back) becomes Pending again; one already Sent, Failed,
    Skipped or claimed stays as it is, so a start time never gets a second
    Reminder (8.3).
    """
    for plan in plans:
        statement = insert(MeetingReminder).values(
            id=uuid.uuid4(),
            meeting_id=plan.meeting_id,
            party=plan.party,
            recipient_account_id=plan.recipient_account_id,
            start_utc=plan.start,
            due_at=plan.due_at,
            status=ReminderStatus.PENDING,
            created_at=now,
            updated_at=now,
        )
        await db.execute(
            statement.on_conflict_do_update(
                index_elements=["meeting_id", "start_utc", "party"],
                set_={
                    "status": ReminderStatus.PENDING,
                    "due_at": statement.excluded.due_at,
                    "recipient_account_id": statement.excluded.recipient_account_id,
                    "updated_at": now,
                },
                where=MeetingReminder.status == ReminderStatus.CANCELLED,
            )
        )


async def cancel_pending_in_session(db: AsyncSession, meeting_id: uuid.UUID, now: datetime) -> None:
    """Mark the Meeting's not-yet-claimed Reminders Cancelled (6.4, 8.4)."""
    await db.execute(
        update(MeetingReminder)
        .where(
            MeetingReminder.meeting_id == meeting_id,
            MeetingReminder.status == ReminderStatus.PENDING,
        )
        .values(status=ReminderStatus.CANCELLED, updated_at=now)
    )


def _row_view(row: MeetingReminder) -> ReminderRowView:
    return ReminderRowView(
        id=row.id,
        meeting_id=row.meeting_id,
        party=row.party,
        recipient_account_id=row.recipient_account_id,
        start=row.start_utc,
        due_at=row.due_at,
    )


def meeting_view(meeting: Meeting, *, has_outcome: bool) -> MeetingView:
    return MeetingView(
        id=meeting.id,
        status=meeting.status,
        start=meeting.start_utc,
        duration_minutes=meeting.duration_minutes,
        owner_admin_id=meeting.owner_admin_account_id,
        request_id=meeting.scheduling_request_id,
        has_outcome=has_outcome,
        ics_sequence=meeting.ics_sequence,
    )


class SqlReminderStore:
    """Each call runs in its own session, independent of any scheduling action."""

    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], clock: Clock = utcnow):
        self._sessionmaker = sessionmaker
        self._clock = clock

    async def claim_due(self, *, now: datetime, limit: int) -> list[ReminderClaim]:
        async with self._sessionmaker() as db:
            rows = (
                await db.scalars(
                    select(MeetingReminder)
                    .where(
                        MeetingReminder.status == ReminderStatus.PENDING,
                        MeetingReminder.due_at <= now,
                    )
                    .order_by(MeetingReminder.due_at)
                    .limit(limit)
                    .with_for_update(skip_locked=True)
                )
            ).all()
            claims: list[ReminderClaim] = []
            for row in rows:
                row.status = ReminderStatus.DISPATCHING
                row.updated_at = now
                meeting = await db.get(Meeting, row.meeting_id)
                if meeting is None:
                    continue
                record = await db.get(CandidateRecord, meeting.record_id)
                if record is None:
                    continue
                has_outcome = bool(
                    await db.scalar(select(exists().where(MeetingOutcome.meeting_id == meeting.id)))
                )
                claims.append(
                    ReminderClaim(
                        row=_row_view(row),
                        meeting=meeting_view(meeting, has_outcome=has_outcome),
                        record=RecordView(id=record.id, lifecycle_state=record.lifecycle_state),
                        candidate_full_name=record.full_name,
                        format_detail=meeting.format_detail,
                    )
                )
            # Committed before any send: a crash now loses the Reminder, never duplicates it.
            await db.commit()
            return claims

    async def finish(self, row_id: uuid.UUID, status: ReminderStatus) -> None:
        async with self._sessionmaker() as db:
            await db.execute(
                update(MeetingReminder)
                .where(MeetingReminder.id == row_id)
                .values(status=status, updated_at=self._clock())
            )
            await db.commit()

    async def plan(self, plans: Sequence[ReminderPlan]) -> None:
        async with self._sessionmaker() as db:
            await plan_in_session(db, plans, self._clock())
            await db.commit()

    async def cancel_pending(self, meeting_id: uuid.UUID) -> None:
        async with self._sessionmaker() as db:
            await cancel_pending_in_session(db, meeting_id, self._clock())
            await db.commit()


@dataclass
class _MemoryRow:
    view: ReminderRowView
    status: ReminderStatus


class InMemoryReminderStore:
    """Same semantics as SqlReminderStore, for tests that need no database.

    Meeting and record snapshots are supplied by the test through ``set_meeting``.
    """

    def __init__(self) -> None:
        self.rows: dict[uuid.UUID, _MemoryRow] = {}
        self._meetings: dict[uuid.UUID, tuple[MeetingView, RecordView, str, str]] = {}

    def set_meeting(
        self, meeting: MeetingView, record: RecordView, *, full_name: str, format_detail: str
    ) -> None:
        self._meetings[meeting.id] = (meeting, record, full_name, format_detail)

    def status_of(self, meeting_id: uuid.UUID, party: ReminderParty) -> list[ReminderStatus]:
        return [
            row.status
            for row in self.rows.values()
            if row.view.meeting_id == meeting_id and row.view.party is party
        ]

    async def claim_due(self, *, now: datetime, limit: int) -> list[ReminderClaim]:
        due = sorted(
            (
                row
                for row in self.rows.values()
                if row.status is ReminderStatus.PENDING and row.view.due_at <= now
            ),
            key=lambda row: row.view.due_at,
        )[:limit]
        claims = []
        for row in due:
            row.status = ReminderStatus.DISPATCHING
            meeting, record, full_name, detail = self._meetings[row.view.meeting_id]
            claims.append(ReminderClaim(row.view, meeting, record, full_name, detail))
        return claims

    async def finish(self, row_id: uuid.UUID, status: ReminderStatus) -> None:
        self.rows[row_id].status = status

    async def plan(self, plans: Sequence[ReminderPlan]) -> None:
        for plan in plans:
            existing = next(
                (
                    row
                    for row in self.rows.values()
                    if (row.view.meeting_id, row.view.start, row.view.party)
                    == (plan.meeting_id, plan.start, plan.party)
                ),
                None,
            )
            if existing is not None:
                if existing.status is ReminderStatus.CANCELLED:
                    existing.status = ReminderStatus.PENDING
                    existing.view = replace(existing.view, due_at=plan.due_at)
                continue
            row_id = uuid.uuid4()
            self.rows[row_id] = _MemoryRow(
                ReminderRowView(
                    id=row_id,
                    meeting_id=plan.meeting_id,
                    party=plan.party,
                    recipient_account_id=plan.recipient_account_id,
                    start=plan.start,
                    due_at=plan.due_at,
                ),
                ReminderStatus.PENDING,
            )

    async def cancel_pending(self, meeting_id: uuid.UUID) -> None:
        for row in self.rows.values():
            if row.view.meeting_id == meeting_id and row.status is ReminderStatus.PENDING:
                row.status = ReminderStatus.CANCELLED


def reminder_intent(claim: ReminderClaim, *, link_base_url: str) -> NotificationIntent:
    """The meeting_reminder intent; its version is the start instant, so the
    Idempotency_Key derives from the Meeting id and start time (8.3)."""
    role: Recipient = "candidate" if claim.row.party is ReminderParty.CANDIDATE else "admin"
    slot = SlotValue(start=claim.meeting.start, duration_minutes=claim.meeting.duration_minutes)
    return NotificationIntent(
        kind=NotificationKind.MEETING_REMINDER,
        recipient_account_id=claim.row.recipient_account_id,
        recipient_role=role,
        entity_id=claim.meeting.id,
        event_version=int(claim.row.start.timestamp()),
        data=meeting_data(
            counterparty=counterparty_for(role, candidate_full_name=claim.candidate_full_name),
            link=link_for(role, base_url=link_base_url, record_id=claim.record.id),
            slot=slot,
            format_detail=claim.format_detail,
        ),
    )


class ReminderDispatcher:
    def __init__(
        self,
        *,
        store: ReminderStore,
        notifier: SchedulingNotifier,
        link_base_url: str,
        batch_size: int,
        clock: Clock = utcnow,
    ) -> None:
        self._store = store
        self._notifier = notifier
        self._link_base_url = link_base_url
        self._batch_size = batch_size
        self._clock = clock

    async def dispatch_due(self) -> int:
        """Send every due, still-valid Reminder once; returns the number sent. Never raises."""
        try:
            claims = await self._store.claim_due(now=self._clock(), limit=self._batch_size)
        except Exception:
            logger.exception("claiming due reminders failed")
            return 0
        sent = 0
        for claim in claims:
            try:
                sent += await self._dispatch(claim)
            except Exception:
                logger.exception("reminder %s failed", claim.row.id)
        return sent

    async def _dispatch(self, claim: ReminderClaim) -> int:
        decision = decide_dispatch(claim.row, claim.meeting, claim.record, now=self._clock())
        if decision is DispatchDecision.NOT_YET:
            await self._store.finish(claim.row.id, ReminderStatus.PENDING)
            return 0
        if decision is DispatchDecision.SKIP:
            await self._store.finish(claim.row.id, ReminderStatus.SKIPPED)
            return 0
        reports = await self._notifier.send(
            [reminder_intent(claim, link_base_url=self._link_base_url)]
        )
        delivered = bool(reports) and all(report.delivered for report in reports)
        # A failed send is recorded and never retried here (8.10).
        await self._store.finish(
            claim.row.id, ReminderStatus.SENT if delivered else ReminderStatus.FAILED
        )
        return 1 if delivered else 0
