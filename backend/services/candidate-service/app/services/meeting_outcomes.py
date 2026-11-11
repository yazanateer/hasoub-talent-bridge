"""Recording the outcome of a held one-on-one, and the outcome queries.

The outcome is an explicit HL_Admin decision only (10.12): it runs the existing
approve or decline transition of candidate-registration-and-review, uncommitted,
in the same transaction as the Meeting_Outcome row and the Meeting's completion
(10.4). If the transition fails, nothing persists (10.9). The write-up is
Internal_Content: it is stored in ``meeting_outcome`` only, never in a timeline
entry, a notification or any AI input (10.10, 10.11, 13.9).
"""

import uuid
from collections.abc import Sequence
from datetime import date

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock, utcnow
from app.models.candidate_record import CandidateRecord
from app.models.enums import MeetingStatus, OutcomeDecision
from app.models.meeting import Meeting, MeetingOutcome
from app.services.candidates import CandidateService
from app.services.errors import NotFound
from app.services.reminders import cancel_pending_in_session, meeting_view
from app.services.scheduling import (
    MeetingBundle,
    Result,
    load_meeting_bundle,
    record_view,
    require_admin,
)
from app.services.scheduling_data import withdraw_open_requests
from app.services.scheduling_notifications import PendingNotifications, SchedulingNotifier
from app.services.scheduling_rules import day_window, decide_outcome
from app.services.session import Session


class OutcomeService:
    def __init__(
        self,
        db: AsyncSession,
        candidates: CandidateService,
        notifier: SchedulingNotifier,
        clock: Clock = utcnow,
    ) -> None:
        self._db = db
        self._candidates = candidates
        self._notifier = notifier
        self._clock = clock

    async def record(
        self,
        *,
        session: Session,
        meeting_id: uuid.UUID,
        decision: str,
        write_up: str,
        decline_message: str | None,
    ) -> Result[Meeting]:
        require_admin(session)
        now = self._clock()
        found = await self._db.get(Meeting, meeting_id)
        if found is None:
            raise NotFound()
        try:
            record = await self._db.scalar(
                select(CandidateRecord)
                .where(CandidateRecord.id == found.record_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            assert record is not None
            meeting = await self._db.get(Meeting, meeting_id, populate_existing=True)
            assert meeting is not None
            has_outcome = bool(
                await self._db.scalar(
                    select(exists().where(MeetingOutcome.meeting_id == meeting.id))
                )
            )
            effects = decide_outcome(
                meeting_view(meeting, has_outcome=has_outcome),
                record_view(record),
                now=now,
                decision=decision,
                write_up=write_up,
                decline_message=decline_message,
            )
            outcome = effects.outcome
            assert outcome is not None
            self._db.add(
                MeetingOutcome(
                    id=uuid.uuid4(),
                    meeting_id=meeting.id,
                    decision=outcome.decision,
                    write_up=outcome.write_up,
                    recorded_by_account_id=session.account_identifier,
                    recorded_at=now,
                )
            )
            meeting.status = MeetingStatus.COMPLETED
            meeting.updated_at = now
            await cancel_pending_in_session(self._db, meeting.id, now)
            await self._db.flush()
            # The existing transitions append the one meeting_outcome_recorded entry,
            # with from/to states and a detail that never holds the write-up (12.7).
            if outcome.decision is OutcomeDecision.APPROVE:
                await self._candidates.approve_uncommitted(
                    session=session,
                    record_id=record.id,
                    event_type=effects.event_type,
                    detail=dict(effects.detail),
                )
                # A replacement proposal can no longer move a completed Meeting.
                await withdraw_open_requests(self._db, record.id, session.account_identifier, now)
            else:
                await self._candidates.decline_uncommitted(
                    session=session,
                    record_id=record.id,
                    message=outcome.decline_message or "",
                    event_type=effects.event_type,
                    detail=dict(effects.detail),
                )
            await self._db.commit()
        except BaseException:
            await self._db.rollback()
            raise
        if outcome.decision is OutcomeDecision.DECLINE:
            # The existing Decline_Message notification, unchanged (10.3).
            await self._candidates.notify_decline(record)
        return Result(meeting, PendingNotifications(self._notifier))

    async def outcome_bundle(self, meeting: Meeting) -> MeetingBundle:
        return await load_meeting_bundle(self._db, meeting, admin=True)

    async def pending_outcome(self, *, session: Session) -> Sequence[MeetingBundle]:
        """Confirmed Meetings that have started and have no outcome, oldest first (10.13)."""
        require_admin(session)
        meetings = (
            await self._db.scalars(
                select(Meeting)
                .where(
                    Meeting.status == MeetingStatus.CONFIRMED,
                    Meeting.start_utc <= self._clock(),
                    ~exists().where(MeetingOutcome.meeting_id == Meeting.id),
                )
                .order_by(Meeting.start_utc, Meeting.id)
            )
        ).all()
        return [await self.outcome_bundle(meeting) for meeting in meetings]

    async def meetings_on_day(
        self, *, session: Session, day: date, utc_offset_minutes: int
    ) -> Sequence[MeetingBundle]:
        """Meetings starting on ``day`` at the viewer's UTC offset, earliest first (10.14)."""
        require_admin(session)
        start, end = day_window(day, utc_offset_minutes)
        meetings = (
            await self._db.scalars(
                select(Meeting)
                .where(Meeting.start_utc >= start, Meeting.start_utc < end)
                .order_by(Meeting.start_utc, Meeting.id)
            )
        ).all()
        return [await self.outcome_bundle(meeting) for meeting in meetings]
