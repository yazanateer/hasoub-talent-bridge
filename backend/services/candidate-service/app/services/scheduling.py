"""One-on-one scheduling: the imperative shell around app/services/scheduling_rules.py.

Every mutating operation follows one outline: service-layer role check ->
resolve the target's record without a lock -> lock the candidate record row
(``SELECT ... FOR UPDATE``, the single lock that serializes a candidate's
scheduling actions, 3.6) -> re-read the target -> ``decide_*`` -> apply the
effects -> append exactly one timeline entry -> commit -> return the collected
notification intents, sent only after the commit (9.9). Any exception before the
commit rolls everything back, the timeline entry included (3.8, 12.3, 12.4).

Candidate lookups are joined to the Candidate's own current record, so a missing
target and someone else's target produce the identical Forbidden (13.4).
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import exists, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock, utcnow
from app.core.config import Settings
from app.models.candidate_record import CandidateRecord
from app.models.candidate_timeline import CandidateTimelineEntry
from app.models.enums import (
    MeetingStatus,
    SchedulingRequestStatus,
    SlotOrigin,
    TimelineEventType,
)
from app.models.meeting import Meeting, MeetingOutcome, MeetingRescheduleRequest
from app.models.scheduling_request import SchedulingRequest, SchedulingSlot
from app.schemas.scheduling import MeetingFormatIn, SlotIn
from app.services.errors import Forbidden, NotFound, SchedulingConflict
from app.services.invitation_builder import InvitationSpec
from app.services.invitations import CalendarMethod
from app.services.reminder_rules import plan_reminders, resolve_reminder_lead
from app.services.reminders import cancel_pending_in_session, meeting_view, plan_in_session
from app.services.scheduling_notifications import (
    NotificationContext,
    PendingNotifications,
    SchedulingNotifier,
    build_intents,
)
from app.services.scheduling_rules import (
    OPEN_STATUSES,
    Effects,
    MeetingView,
    RecordView,
    RequestView,
    SlotView,
    decide_cancel,
    decide_counter,
    decide_counter_accept,
    decide_counter_reject,
    decide_propose,
    decide_reschedule_request,
    decide_select,
    decide_withdraw,
)
from app.services.session import Role, Session
from app.services.slots import FormatValue, SlotValue, normalize_start
from app.services.timeline import TimelineService


@dataclass
class Result[T]:
    value: T
    # Intents of the committed action; ``send()`` is safe to call once, never raises.
    pending: PendingNotifications


@dataclass(frozen=True)
class MeetingBundle:
    meeting: Meeting
    reschedule_requests: Sequence[MeetingRescheduleRequest]
    # Loaded for HL_Admin reads only; always None on a Candidate read.
    outcome: MeetingOutcome | None


@dataclass(frozen=True)
class RequestBundle:
    request: SchedulingRequest
    meeting: MeetingBundle | None
    # The confirmed Meeting an open replacement request would move.
    replaces: Meeting | None


async def load_meeting_bundle(db: AsyncSession, meeting: Meeting, *, admin: bool) -> MeetingBundle:
    """A Meeting with what its audience may see; the outcome is read for admins only."""
    reschedule_requests: Sequence[MeetingRescheduleRequest] = ()
    outcome: MeetingOutcome | None = None
    if admin:
        reschedule_requests = (
            await db.scalars(
                select(MeetingRescheduleRequest)
                .where(MeetingRescheduleRequest.meeting_id == meeting.id)
                .order_by(MeetingRescheduleRequest.requested_at)
            )
        ).all()
        outcome = await db.scalar(
            select(MeetingOutcome).where(MeetingOutcome.meeting_id == meeting.id)
        )
    return MeetingBundle(meeting, reschedule_requests, outcome)


def require_admin(session: Session) -> None:
    # Service-layer check, independent of the router's require_role (13.1).
    if not session.is_admin:
        raise Forbidden()


def require_candidate(session: Session) -> None:
    if session.role is not Role.CANDIDATE:
        raise Forbidden()


def request_view(request: SchedulingRequest) -> RequestView:
    return RequestView(
        id=request.id,
        status=request.status,
        proposed_by=request.proposed_by_account_id,
        slots=tuple(
            SlotView(
                id=slot.id,
                origin=slot.origin,
                start=slot.start_utc,
                duration_minutes=slot.duration_minutes,
            )
            for slot in request.slots
        ),
        replaces_meeting_id=request.replaces_meeting_id,
        format=FormatValue(kind=request.meeting_format, detail=request.format_detail),
    )


def record_view(record: CandidateRecord) -> RecordView:
    return RecordView(id=record.id, lifecycle_state=record.lifecycle_state)


class SchedulingService:
    def __init__(
        self,
        db: AsyncSession,
        notifier: SchedulingNotifier,
        settings: Settings,
        clock: Clock = utcnow,
    ) -> None:
        self._db = db
        self._notifier = notifier
        self._settings = settings
        self._clock = clock
        self._timeline = TimelineService(db)

    # Loading.

    async def _lock_record(self, record_id: uuid.UUID) -> CandidateRecord | None:
        # populate_existing: re-read the locked row, never a stale identity-map copy.
        return await self._db.scalar(
            select(CandidateRecord)
            .where(CandidateRecord.id == record_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def _reload[M](self, model: type[M], target_id: uuid.UUID) -> M:
        row = await self._db.get(model, target_id, populate_existing=True)
        if row is None:  # removed between lookup and lock; rows are never deleted
            raise NotFound()
        return row

    async def _open_request(self, record_id: uuid.UUID) -> SchedulingRequest | None:
        return await self._db.scalar(
            select(SchedulingRequest)
            .where(
                SchedulingRequest.record_id == record_id,
                SchedulingRequest.status.in_(OPEN_STATUSES),
            )
            .execution_options(populate_existing=True)
        )

    async def _live_meeting(self, record_id: uuid.UUID) -> Meeting | None:
        return await self._db.scalar(
            select(Meeting)
            .where(Meeting.record_id == record_id, Meeting.status == MeetingStatus.CONFIRMED)
            .execution_options(populate_existing=True)
        )

    async def _has_outcome(self, meeting_id: uuid.UUID) -> bool:
        return bool(
            await self._db.scalar(select(exists().where(MeetingOutcome.meeting_id == meeting_id)))
        )

    async def _meeting_view(self, meeting: Meeting | None) -> MeetingView | None:
        if meeting is None:
            return None
        return meeting_view(meeting, has_outcome=await self._has_outcome(meeting.id))

    async def _admin_request(self, request_id: uuid.UUID) -> SchedulingRequest:
        request = await self._db.get(SchedulingRequest, request_id)
        if request is None:
            raise NotFound()
        return request

    async def _own_request(self, session: Session, request_id: uuid.UUID) -> SchedulingRequest:
        """The Candidate's request, or Forbidden whether it is missing or foreign (13.4)."""
        request = await self._db.scalar(
            select(SchedulingRequest)
            .join(CandidateRecord, CandidateRecord.id == SchedulingRequest.record_id)
            .where(
                SchedulingRequest.id == request_id,
                CandidateRecord.account_identifier == session.account_identifier,
                CandidateRecord.is_current.is_(True),
            )
        )
        if request is None:
            raise Forbidden()
        return request

    async def _own_meeting(self, session: Session, meeting_id: uuid.UUID) -> Meeting:
        """The Candidate's Meeting, or Forbidden whether it is missing or foreign (13.4)."""
        meeting = await self._db.scalar(
            select(Meeting)
            .join(CandidateRecord, CandidateRecord.id == Meeting.record_id)
            .where(
                Meeting.id == meeting_id,
                CandidateRecord.account_identifier == session.account_identifier,
                CandidateRecord.is_current.is_(True),
            )
        )
        if meeting is None:
            raise Forbidden()
        return meeting

    async def _own_record(self, session: Session) -> CandidateRecord | None:
        return await self._db.scalar(
            select(CandidateRecord).where(
                CandidateRecord.account_identifier == session.account_identifier,
                CandidateRecord.is_current.is_(True),
            )
        )

    # Applying.

    async def _append(
        self, record: CandidateRecord, effects: Effects, actor: str, at: datetime, **kw: Any
    ) -> CandidateTimelineEntry:
        return await self._timeline.append(
            record_id=record.id,
            event_type=effects.event_type,
            from_state=kw.get("from_state"),
            to_state=kw.get("to_state"),
            actor_id=actor,
            at=at,
            detail=dict(effects.detail),
        )

    async def _commit(self) -> None:
        try:
            await self._db.commit()
        except IntegrityError as exc:
            # A partial unique index caught a race the record lock did not (3.6).
            await self._db.rollback()
            raise SchedulingConflict(
                "scheduling_request_exists", "A concurrent scheduling action was applied first."
            ) from exc

    def _pending(self, effects: Effects, ctx: NotificationContext) -> PendingNotifications:
        return PendingNotifications(self._notifier, build_intents(effects.notify, ctx))

    def _context(
        self,
        record: CandidateRecord,
        *,
        admin_id: str,
        entity_id: uuid.UUID,
        event_version: int,
        **kw: Any,
    ) -> NotificationContext:
        return NotificationContext(
            record_id=record.id,
            candidate_account_id=record.account_identifier,
            candidate_full_name=record.full_name,
            admin_account_id=admin_id,
            entity_id=entity_id,
            event_version=event_version,
            link_base_url=self._settings.email_link_base_url,
            **kw,
        )

    # Propose and withdraw (HL_Admin).

    async def propose(
        self,
        *,
        session: Session,
        record_id: uuid.UUID,
        slots: Sequence[SlotIn],
        fmt: MeetingFormatIn,
    ) -> Result[SchedulingRequest]:
        """A fresh proposal (Under_Review) or a reschedule proposal (One_on_One_Scheduled)."""
        require_admin(session)
        now = self._clock()
        values = [
            SlotValue(start=normalize_start(slot.start), duration_minutes=slot.duration_minutes)
            for slot in slots
        ]
        try:
            record = await self._lock_record(record_id)
            if record is None:
                raise NotFound()
            open_request = await self._open_request(record.id)
            effects = decide_propose(
                record_view(record),
                request_view(open_request) if open_request else None,
                await self._meeting_view(await self._live_meeting(record.id)),
                now=now,
                slots=values,
                format_kind=fmt.kind,
                format_detail=fmt.detail,
                admin_id=session.account_identifier,
                new_request_id=uuid.uuid4(),
            )
            assert effects.request_id is not None and effects.format is not None
            request = SchedulingRequest(
                id=effects.request_id,
                record_id=record.id,
                status=SchedulingRequestStatus.PROPOSED,
                proposed_by_account_id=session.account_identifier,
                meeting_format=effects.format.kind,
                format_detail=effects.format.detail,
                replaces_meeting_id=effects.replaces_meeting_id,
                created_at=now,
                updated_at=now,
                slots=[
                    SchedulingSlot(
                        id=uuid.uuid4(),
                        origin=SlotOrigin.PROPOSAL,
                        start_utc=value.start,
                        duration_minutes=value.duration_minutes,
                        ordinal=index,
                    )
                    for index, value in enumerate(effects.new_slots)
                ],
            )
            self._db.add(request)
            await self._db.flush()
            entry = await self._append(record, effects, session.account_identifier, now)
            ctx = self._context(
                record,
                admin_id=session.account_identifier,
                entity_id=request.id,
                event_version=entry.seq,
                slots=effects.new_slots,
                format_detail=effects.format.detail,
            )
            await self._commit()
        except BaseException:
            await self._db.rollback()
            raise
        return Result(request, self._pending(effects, ctx))

    async def withdraw(
        self, *, session: Session, request_id: uuid.UUID
    ) -> Result[SchedulingRequest]:
        """Proposed/Countered -> Withdrawn (1.9 to 1.11). No notification."""
        require_admin(session)
        now = self._clock()
        found = await self._admin_request(request_id)
        try:
            record = await self._lock_record(found.record_id)
            assert record is not None
            request = await self._reload(SchedulingRequest, request_id)
            effects = decide_withdraw(request_view(request))
            request.status = SchedulingRequestStatus.WITHDRAWN
            request.updated_at = now
            await self._append(record, effects, session.account_identifier, now)
            await self._commit()
        except BaseException:
            await self._db.rollback()
            raise
        return Result(request, PendingNotifications(self._notifier))

    # Confirmation: candidate selection and admin counter acceptance.

    async def _replaced_view(self, request: SchedulingRequest) -> MeetingView | None:
        if request.replaces_meeting_id is None:
            return None
        return await self._meeting_view(
            await self._db.get(Meeting, request.replaces_meeting_id, populate_existing=True)
        )

    async def _plan_reminders(
        self, meeting: Meeting, record: CandidateRecord, now: datetime
    ) -> None:
        await plan_in_session(
            self._db,
            plan_reminders(
                meeting_id=meeting.id,
                start=meeting.start_utc,
                now=now,
                lead=resolve_reminder_lead(self._settings.reminder_lead_time_minutes),
                candidate_id=record.account_identifier,
                admin_id=meeting.owner_admin_account_id,
            ),
            now,
        )

    async def _apply_confirm(
        self,
        record: CandidateRecord,
        request: SchedulingRequest,
        effects: Effects,
        actor: str,
        now: datetime,
    ) -> Result[Meeting]:
        """Create or move the Meeting, confirm the request, move the lifecycle in fresh
        mode only, re-plan Reminders and append one entry, in one transaction (3.1, 5.4)."""
        change = effects.meeting_change
        assert change is not None
        if change.create:
            meeting = Meeting(
                id=change.meeting_id,
                record_id=record.id,
                status=MeetingStatus.CONFIRMED,
                created_at=now,
            )
            self._db.add(meeting)
        else:
            meeting = await self._reload(Meeting, change.meeting_id)
            await cancel_pending_in_session(self._db, meeting.id, now)
        meeting.scheduling_request_id = request.id
        meeting.owner_admin_account_id = change.owner_admin_id
        meeting.start_utc = change.start
        meeting.duration_minutes = change.duration_minutes
        meeting.meeting_format = change.format.kind
        meeting.format_detail = change.format.detail
        meeting.ics_sequence = change.ics_sequence
        meeting.updated_at = now
        request.status = SchedulingRequestStatus.CONFIRMED
        request.updated_at = now
        from_state = to_state = None
        if effects.lifecycle_target is not None:
            from_state, to_state = record.lifecycle_state, effects.lifecycle_target
            record.lifecycle_state = to_state
            record.updated_at = now
        await self._db.flush()
        await self._plan_reminders(meeting, record, now)
        entry = await self._append(
            record, effects, actor, now, from_state=from_state, to_state=to_state
        )
        slot = SlotValue(start=change.start, duration_minutes=change.duration_minutes)
        ctx = self._context(
            record,
            admin_id=change.owner_admin_id,
            entity_id=meeting.id,
            event_version=entry.seq,
            meeting_slot=slot,
            format_detail=change.format.detail,
            invitation=InvitationSpec(
                meeting_id=meeting.id,
                method=CalendarMethod.REQUEST,
                sequence=change.ics_sequence,
                start=change.start,
                duration_minutes=change.duration_minutes,
                format_kind=change.format.kind,
                format_detail=change.format.detail,
            ),
        )
        await self._commit()
        return Result(meeting, self._pending(effects, ctx))

    async def select_slot(
        self, *, session: Session, request_id: uuid.UUID, slot_id: uuid.UUID
    ) -> Result[Meeting]:
        """The Candidate accepts one proposed Slot (3.1 to 3.6)."""
        require_candidate(session)
        now = self._clock()
        found = await self._own_request(session, request_id)
        try:
            record = await self._lock_record(found.record_id)
            assert record is not None
            request = await self._reload(SchedulingRequest, request_id)
            effects = decide_select(
                record_view(record),
                request_view(request),
                await self._replaced_view(request),
                slot_id,
                now=now,
                new_meeting_id=uuid.uuid4(),
            )
            return await self._apply_confirm(
                record, request, effects, session.account_identifier, now
            )
        except BaseException:
            await self._db.rollback()
            raise

    async def accept_counter(
        self, *, session: Session, request_id: uuid.UUID, slot_id: uuid.UUID
    ) -> Result[Meeting]:
        """The HL_Admin accepts one counter-proposed Slot (4.6, 4.8, 4.9)."""
        require_admin(session)
        now = self._clock()
        found = await self._admin_request(request_id)
        try:
            record = await self._lock_record(found.record_id)
            assert record is not None
            request = await self._reload(SchedulingRequest, request_id)
            effects = decide_counter_accept(
                record_view(record),
                request_view(request),
                await self._replaced_view(request),
                slot_id,
                now=now,
                new_meeting_id=uuid.uuid4(),
            )
            return await self._apply_confirm(
                record, request, effects, session.account_identifier, now
            )
        except BaseException:
            await self._db.rollback()
            raise

    async def submit_counter(
        self, *, session: Session, request_id: uuid.UUID, slots: Sequence[SlotIn]
    ) -> Result[SchedulingRequest]:
        """The Candidate's one Counter_Proposal of 1 to 5 Slots (4.1 to 4.5)."""
        require_candidate(session)
        now = self._clock()
        values = [
            SlotValue(start=normalize_start(slot.start), duration_minutes=slot.duration_minutes)
            for slot in slots
        ]
        found = await self._own_request(session, request_id)
        try:
            record = await self._lock_record(found.record_id)
            assert record is not None
            request = await self._reload(SchedulingRequest, request_id)
            effects = decide_counter(request_view(request), values, now=now)
            request.slots.extend(
                SchedulingSlot(
                    id=uuid.uuid4(),
                    origin=SlotOrigin.COUNTER,
                    start_utc=value.start,
                    duration_minutes=value.duration_minutes,
                    ordinal=index,
                )
                for index, value in enumerate(effects.counter_slots)
            )
            request.status = SchedulingRequestStatus.COUNTERED
            request.updated_at = now
            await self._db.flush()
            entry = await self._append(record, effects, session.account_identifier, now)
            ctx = self._context(
                record,
                admin_id=request.proposed_by_account_id,
                entity_id=request.id,
                event_version=entry.seq,
                slots=effects.counter_slots,
            )
            await self._commit()
        except BaseException:
            await self._db.rollback()
            raise
        return Result(request, self._pending(effects, ctx))

    async def reject_counter(
        self, *, session: Session, request_id: uuid.UUID
    ) -> Result[SchedulingRequest]:
        """Countered -> Unresolved; any confirmed Meeting stays as it is (4.7, 5.7)."""
        require_admin(session)
        now = self._clock()
        found = await self._admin_request(request_id)
        try:
            record = await self._lock_record(found.record_id)
            assert record is not None
            request = await self._reload(SchedulingRequest, request_id)
            effects = decide_counter_reject(request_view(request))
            request.status = SchedulingRequestStatus.UNRESOLVED
            request.updated_at = now
            entry = await self._append(record, effects, session.account_identifier, now)
            ctx = self._context(
                record,
                admin_id=request.proposed_by_account_id,
                entity_id=request.id,
                event_version=entry.seq,
            )
            await self._commit()
        except BaseException:
            await self._db.rollback()
            raise
        return Result(request, self._pending(effects, ctx))

    # Reschedule request and cancel.

    async def request_reschedule(
        self, *, session: Session, meeting_id: uuid.UUID, reason: str | None
    ) -> Result[Meeting]:
        """The Candidate asks to reschedule; the Meeting stays Confirmed (5.2, 5.3, 5.6)."""
        require_candidate(session)
        now = self._clock()
        found = await self._own_meeting(session, meeting_id)
        try:
            record = await self._lock_record(found.record_id)
            assert record is not None
            meeting = await self._reload(Meeting, meeting_id)
            view = await self._meeting_view(meeting)
            assert view is not None
            effects = decide_reschedule_request(view, now=now, reason=reason)
            self._db.add(
                MeetingRescheduleRequest(
                    id=uuid.uuid4(),
                    meeting_id=meeting.id,
                    requested_by_account_id=session.account_identifier,
                    reason=effects.reason,
                    requested_at=now,
                )
            )
            entry = await self._append(record, effects, session.account_identifier, now)
            ctx = self._context(
                record,
                admin_id=meeting.owner_admin_account_id,
                entity_id=meeting.id,
                event_version=entry.seq,
                meeting_slot=SlotValue(
                    start=meeting.start_utc, duration_minutes=meeting.duration_minutes
                ),
                reason=effects.reason,
            )
            await self._commit()
        except BaseException:
            await self._db.rollback()
            raise
        return Result(meeting, self._pending(effects, ctx))

    async def cancel(
        self, *, session: Session, meeting_id: uuid.UUID, reason: str | None
    ) -> Result[Meeting]:
        """Any HL_Admin, or the linked Candidate, cancels a future Confirmed Meeting (6.1, 13.5).

        Meeting and request become Cancelled, the record returns to Under_Review
        through the cancel-only edge, pending Reminders are cancelled and an open
        replacement request is withdrawn, all in one transaction (6.2, 6.4, 6.9).
        """
        if session.is_admin:
            found = await self._db.get(Meeting, meeting_id)
            if found is None:
                raise NotFound()
        elif session.role is Role.CANDIDATE:
            found = await self._own_meeting(session, meeting_id)
        else:
            raise Forbidden()
        now = self._clock()
        try:
            record = await self._lock_record(found.record_id)
            assert record is not None
            meeting = await self._reload(Meeting, meeting_id)
            open_request = await self._open_request(record.id)
            view = await self._meeting_view(meeting)
            assert view is not None
            effects = decide_cancel(
                view,
                record_view(record),
                request_view(open_request) if open_request else None,
                now=now,
                reason=reason,
            )
            assert effects.meeting_sequence is not None and effects.lifecycle_target is not None
            meeting.status = MeetingStatus.CANCELLED
            meeting.cancel_reason = effects.reason
            meeting.cancelled_by_account_id = session.account_identifier
            meeting.cancelled_by_role = session.role.value
            meeting.cancelled_at = now
            meeting.ics_sequence = effects.meeting_sequence
            meeting.updated_at = now
            current = await self._reload(SchedulingRequest, meeting.scheduling_request_id)
            current.status = SchedulingRequestStatus.CANCELLED
            current.updated_at = now
            from_state = record.lifecycle_state
            record.lifecycle_state = effects.lifecycle_target
            record.updated_at = now
            await cancel_pending_in_session(self._db, meeting.id, now)
            await self._db.flush()
            entry = await self._append(
                record,
                effects,
                session.account_identifier,
                now,
                from_state=from_state,
                to_state=effects.lifecycle_target,
            )
            if open_request is not None and effects.withdraw_request_id == open_request.id:
                open_request.status = SchedulingRequestStatus.WITHDRAWN
                open_request.updated_at = now
                await self._timeline.append(
                    record_id=record.id,
                    event_type=TimelineEventType.PROPOSAL_WITHDRAWN,
                    from_state=None,
                    to_state=None,
                    actor_id=session.account_identifier,
                    at=now,
                    detail={
                        "scheduling_request_id": str(open_request.id),
                        "meeting_id": str(meeting.id),
                    },
                )
            ctx = self._context(
                record,
                admin_id=meeting.owner_admin_account_id,
                entity_id=meeting.id,
                event_version=entry.seq,
                meeting_slot=SlotValue(
                    start=meeting.start_utc, duration_minutes=meeting.duration_minutes
                ),
                format_detail=meeting.format_detail,
                reason=effects.reason,
                invitation=InvitationSpec(
                    meeting_id=meeting.id,
                    method=CalendarMethod.CANCEL,
                    sequence=effects.meeting_sequence,
                    start=meeting.start_utc,
                    duration_minutes=meeting.duration_minutes,
                    format_kind=meeting.meeting_format,
                    format_detail=meeting.format_detail,
                ),
            )
            await self._commit()
        except BaseException:
            await self._db.rollback()
            raise
        return Result(meeting, self._pending(effects, ctx))

    # Reads.

    async def _bundle(self, request: SchedulingRequest, *, admin: bool) -> RequestBundle:
        meeting = await self._db.scalar(
            select(Meeting).where(Meeting.scheduling_request_id == request.id)
        )
        replaces: Meeting | None = None
        if request.replaces_meeting_id is not None and request.status in OPEN_STATUSES:
            replaces = await self._db.get(Meeting, request.replaces_meeting_id)
        return RequestBundle(
            request=request,
            meeting=await self.meeting_bundle(meeting, admin=admin) if meeting else None,
            replaces=replaces,
        )

    async def meeting_bundle(self, meeting: Meeting, *, admin: bool) -> MeetingBundle:
        return await load_meeting_bundle(self._db, meeting, admin=admin)

    async def admin_bundle(self, request: SchedulingRequest) -> RequestBundle:
        return await self._bundle(request, admin=True)

    async def candidate_bundle(self, request: SchedulingRequest) -> RequestBundle:
        return await self._bundle(request, admin=False)

    async def current_for_candidate(self, *, session: Session) -> RequestBundle:
        """The open request, else the most recent one (2.1); NotFound when there is none (2.7)."""
        require_candidate(session)
        record = await self._own_record(session)
        if record is None:
            raise NotFound("No scheduling request exists.")
        request = await self._open_request(record.id) or await self._db.scalar(
            select(SchedulingRequest)
            .where(SchedulingRequest.record_id == record.id)
            .order_by(SchedulingRequest.created_at.desc(), SchedulingRequest.id)
            .limit(1)
        )
        if request is None:
            raise NotFound("No scheduling request exists.")
        return await self.candidate_bundle(request)

    async def history_for_admin(
        self, *, session: Session, record_id: uuid.UUID
    ) -> list[RequestBundle]:
        """Every request of the record, oldest first (2.6); empty when none (2.8)."""
        require_admin(session)
        if await self._db.get(CandidateRecord, record_id) is None:
            raise NotFound()
        requests = (
            await self._db.scalars(
                select(SchedulingRequest)
                .where(SchedulingRequest.record_id == record_id)
                .order_by(SchedulingRequest.created_at, SchedulingRequest.id)
            )
        ).all()
        return [await self.admin_bundle(request) for request in requests]
