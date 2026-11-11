"""The Scheduling_Request / Meeting state machine as data, with guards and effects.

Pure: no FastAPI, no SQLAlchemy. Each ``decide_*`` checks its guards in a fixed
order (existence, done by the caller -> state/status 409 -> payload validity 422
-> time availability 409) and either raises a ServiceError or returns an
``Effects`` value describing every change. Nothing here mutates anything;
``SchedulingService`` applies the effects in one transaction.
"""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal

from app.models.enums import (
    LifecycleState,
    MeetingStatus,
    OutcomeDecision,
    SchedulingRequestStatus,
    SlotOrigin,
    TimelineEventType,
)
from app.services.errors import SchedulingConflict, SlotNotInProposal, ValidationFailed
from app.services.lifecycle import LifecycleStateMachine, TransitionCause
from app.services.slots import (
    MIN_COUNTER_SLOTS,
    MIN_PROPOSAL_SLOTS,
    FieldProblem,
    FormatValue,
    OutcomeInput,
    SlotValue,
    format_value,
    is_selectable,
    normalize_reason,
    raise_if_problems,
    validate_format,
    validate_outcome,
    validate_slot_set,
)

_R = SchedulingRequestStatus
_M = MeetingStatus
_S = LifecycleState

REQUEST_TRANSITIONS: frozenset[tuple[SchedulingRequestStatus, SchedulingRequestStatus]] = frozenset(
    {
        (_R.PROPOSED, _R.CONFIRMED),
        (_R.PROPOSED, _R.COUNTERED),
        (_R.PROPOSED, _R.WITHDRAWN),
        (_R.COUNTERED, _R.CONFIRMED),
        (_R.COUNTERED, _R.UNRESOLVED),
        (_R.COUNTERED, _R.WITHDRAWN),
        (_R.CONFIRMED, _R.CANCELLED),
    }
)
MEETING_TRANSITIONS: frozenset[tuple[MeetingStatus, MeetingStatus]] = frozenset(
    {(_M.CONFIRMED, _M.CANCELLED), (_M.CONFIRMED, _M.COMPLETED)}
)
# Requests awaiting a party; at most one per record.
OPEN_STATUSES: frozenset[SchedulingRequestStatus] = frozenset({_R.PROPOSED, _R.COUNTERED})
# Withdrawn, Cancelled and Unresolved appear only as targets, so they are terminal.

MIN_UTC_OFFSET_MINUTES, MAX_UTC_OFFSET_MINUTES = -840, 840

_LIFECYCLE = LifecycleStateMachine()

NotifyKind = Literal[
    "slot_proposed",
    "counter_proposed",
    "counter_accepted",
    "counter_rejected",
    "meeting_confirmed",
    "reschedule_requested",
    "meeting_rescheduled",
    "meeting_cancelled",
    "meeting_reminder",
]
Recipient = Literal["candidate", "admin"]


# Immutable views of persisted state.


@dataclass(frozen=True)
class RecordView:
    id: uuid.UUID
    lifecycle_state: LifecycleState


@dataclass(frozen=True)
class SlotView:
    id: uuid.UUID
    origin: SlotOrigin
    start: datetime
    duration_minutes: int

    @property
    def value(self) -> SlotValue:
        return SlotValue(start=self.start, duration_minutes=self.duration_minutes)


@dataclass(frozen=True)
class RequestView:
    id: uuid.UUID
    status: SchedulingRequestStatus
    proposed_by: str
    slots: tuple[SlotView, ...]
    replaces_meeting_id: uuid.UUID | None
    format: FormatValue

    def slots_of(self, origin: SlotOrigin) -> tuple[SlotView, ...]:
        return tuple(slot for slot in self.slots if slot.origin is origin)


@dataclass(frozen=True)
class MeetingView:
    id: uuid.UUID
    status: MeetingStatus
    start: datetime
    duration_minutes: int
    owner_admin_id: str
    request_id: uuid.UUID
    has_outcome: bool
    ics_sequence: int


# Effects.


@dataclass(frozen=True)
class Notify:
    kind: NotifyKind
    recipient: Recipient
    # Whether the message carries the Meeting's Calendar_Invitation.
    with_invitation: bool = False


@dataclass(frozen=True)
class MeetingChange:
    """Create a Meeting, or move an existing one (same id, so the same UID)."""

    meeting_id: uuid.UUID
    create: bool
    request_id: uuid.UUID
    owner_admin_id: str
    start: datetime
    duration_minutes: int
    format: FormatValue
    ics_sequence: int


@dataclass(frozen=True)
class Effects:
    event_type: TimelineEventType
    # Allow-listed timeline detail; never a reason, write-up or decline text.
    detail: Mapping[str, str]
    # New status of the request the action targets (or the Meeting's current request).
    request_id: uuid.UUID | None = None
    request_status: SchedulingRequestStatus | None = None
    meeting_id: uuid.UUID | None = None
    meeting_status: MeetingStatus | None = None
    meeting_change: MeetingChange | None = None
    # Incremented calendar sequence for a cancel (the CANCEL invitation).
    meeting_sequence: int | None = None
    lifecycle_target: LifecycleState | None = None
    lifecycle_cause: TransitionCause | None = None
    # A second request withdrawn in the same transaction (open replacement on cancel).
    withdraw_request_id: uuid.UUID | None = None
    cancel_reminders: bool = False
    plan_reminders: bool = False
    notify: tuple[Notify, ...] = ()


@dataclass(frozen=True)
class ProposeEffects(Effects):
    new_slots: tuple[SlotValue, ...] = ()
    format: FormatValue | None = None
    replaces_meeting_id: uuid.UUID | None = None


@dataclass(frozen=True)
class CounterEffects(Effects):
    counter_slots: tuple[SlotValue, ...] = ()


@dataclass(frozen=True)
class CancelEffects(Effects):
    reason: str | None = None


@dataclass(frozen=True)
class RescheduleRequestEffects(Effects):
    reason: str | None = None


@dataclass(frozen=True)
class OutcomeEffects(Effects):
    outcome: OutcomeInput | None = None


def iso_utc(value: datetime) -> str:
    """ISO 8601 in UTC with a ``Z`` suffix, e.g. ``2026-11-05T14:00:00Z``."""
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _detail(
    request_id: uuid.UUID, meeting_id: uuid.UUID | None = None, slot_start: datetime | None = None
) -> dict[str, str]:
    detail = {"scheduling_request_id": str(request_id)}
    if meeting_id is not None:
        detail["meeting_id"] = str(meeting_id)
    if slot_start is not None:
        detail["slot_start"] = iso_utc(slot_start)
    return detail


def _request_conflict(request: RequestView, message: str) -> SchedulingConflict:
    return SchedulingConflict(
        "scheduling_request_status_conflict", message, current_status=request.status.value
    )


def _slots_problems(
    slots: Sequence[SlotValue], *, now: datetime, min_count: int
) -> list[FieldProblem]:
    return validate_slot_set(slots, now=now, min_count=min_count)


# Propose and withdraw.


def decide_propose(
    record: RecordView,
    open_request: RequestView | None,
    live_meeting: MeetingView | None,
    *,
    now: datetime,
    slots: Sequence[SlotValue],
    format_kind: str,
    format_detail: str,
    admin_id: str,
    new_request_id: uuid.UUID,
) -> ProposeEffects:
    """Fresh proposal (Under_Review) or reschedule proposal (One_on_One_Scheduled).

    The mode comes from server state, never from the client (design decision 1).
    """
    if open_request is not None:
        raise SchedulingConflict(
            "scheduling_request_exists",
            "The candidate already has an open scheduling request.",
            current_status=open_request.status.value,
        )
    replaces: uuid.UUID | None = None
    if record.lifecycle_state is _S.UNDER_REVIEW and live_meeting is None:
        pass
    elif record.lifecycle_state is _S.ONE_ON_ONE_SCHEDULED and live_meeting is not None:
        if live_meeting.start <= now:
            raise SchedulingConflict(
                "meeting_not_reschedulable",
                "The meeting has already started and cannot be rescheduled.",
                current_status=live_meeting.status.value,
            )
        replaces = live_meeting.id
    elif live_meeting is not None:
        raise SchedulingConflict(
            "scheduling_request_exists",
            "The candidate already has a confirmed meeting.",
            current_status=live_meeting.status.value,
        )
    else:
        raise SchedulingConflict(
            "scheduling_request_status_conflict",
            "Meeting times can only be proposed for a candidate under review.",
            current_status=record.lifecycle_state.value,
        )
    problems = _slots_problems(slots, now=now, min_count=MIN_PROPOSAL_SLOTS)
    problems += validate_format(format_kind, format_detail)
    raise_if_problems(problems)
    return ProposeEffects(
        event_type=TimelineEventType.SLOT_PROPOSED,
        detail=_detail(new_request_id, replaces),
        request_id=new_request_id,
        request_status=_R.PROPOSED,
        new_slots=tuple(slots),
        format=format_value(format_kind, format_detail),
        replaces_meeting_id=replaces,
        notify=(Notify("slot_proposed", "candidate"),),
    )


def decide_withdraw(request: RequestView) -> Effects:
    if request.status not in OPEN_STATUSES:
        raise _request_conflict(request, "Only an open scheduling request can be withdrawn.")
    return Effects(
        event_type=TimelineEventType.PROPOSAL_WITHDRAWN,
        detail=_detail(request.id, request.replaces_meeting_id),
        request_id=request.id,
        request_status=_R.WITHDRAWN,
    )


# Confirmation: candidate selection and admin counter acceptance.


def _confirm(
    record: RecordView,
    request: RequestView,
    replaced: MeetingView | None,
    slot: SlotView,
    *,
    now: datetime,
    new_meeting_id: uuid.UUID,
    counter: bool,
) -> Effects:
    if request.replaces_meeting_id is None:
        # Fresh mode: the first Meeting moves the record into One_on_One_Scheduled.
        _LIFECYCLE.transition(record.lifecycle_state, _S.ONE_ON_ONE_SCHEDULED)
        change = MeetingChange(
            meeting_id=new_meeting_id,
            create=True,
            request_id=request.id,
            owner_admin_id=request.proposed_by,
            start=slot.start,
            duration_minutes=slot.duration_minutes,
            format=request.format,
            ics_sequence=0,
        )
        event = TimelineEventType.COUNTER_ACCEPTED if counter else TimelineEventType.SLOT_ACCEPTED
        notify = (
            Notify("counter_accepted" if counter else "meeting_confirmed", "candidate", True),
            Notify("meeting_confirmed", "admin", True),
        )
        target: LifecycleState | None = _S.ONE_ON_ONE_SCHEDULED
    else:
        # Reschedule mode: move the existing Meeting; the lifecycle stays (5.4, 11.4).
        if (
            replaced is None
            or replaced.id != request.replaces_meeting_id
            or replaced.status is not _M.CONFIRMED
            or replaced.start <= now
        ):
            raise SchedulingConflict(
                "meeting_not_reschedulable",
                "The meeting can no longer be rescheduled.",
                current_status=replaced.status.value if replaced else None,
            )
        if record.lifecycle_state is not _S.ONE_ON_ONE_SCHEDULED:
            raise SchedulingConflict(
                "scheduling_request_status_conflict",
                "The candidate is no longer scheduled for a one-on-one.",
                current_status=record.lifecycle_state.value,
            )
        change = MeetingChange(
            meeting_id=replaced.id,
            create=False,
            request_id=request.id,
            owner_admin_id=request.proposed_by,
            start=slot.start,
            duration_minutes=slot.duration_minutes,
            format=request.format,
            ics_sequence=replaced.ics_sequence + 1,
        )
        event = TimelineEventType.MEETING_RESCHEDULED
        notify = (
            Notify("meeting_rescheduled", "candidate", True),
            Notify("meeting_rescheduled", "admin", True),
        )
        target = None
    return Effects(
        event_type=event,
        detail=_detail(request.id, change.meeting_id, slot.start),
        request_id=request.id,
        request_status=_R.CONFIRMED,
        meeting_id=change.meeting_id,
        meeting_change=change,
        lifecycle_target=target,
        cancel_reminders=not change.create,
        plan_reminders=True,
        notify=notify,
    )


def _pick_slot(request: RequestView, slot_id: uuid.UUID, origin: SlotOrigin) -> SlotView:
    for slot in request.slots_of(origin):
        if slot.id == slot_id:
            return slot
    raise SlotNotInProposal()


def decide_select(
    record: RecordView,
    request: RequestView,
    replaced: MeetingView | None,
    slot_id: uuid.UUID,
    *,
    now: datetime,
    new_meeting_id: uuid.UUID,
) -> Effects:
    """Candidate accepts one proposed Slot (3.1 to 3.4, 5.4)."""
    if request.status is not _R.PROPOSED:
        raise _request_conflict(request, "The scheduling request is not open for selection.")
    slot = _pick_slot(request, slot_id, SlotOrigin.PROPOSAL)
    if not is_selectable(slot.value, now=now):
        raise SchedulingConflict("slot_unavailable", "The selected slot is no longer available.")
    return _confirm(
        record, request, replaced, slot, now=now, new_meeting_id=new_meeting_id, counter=False
    )


def decide_counter(
    request: RequestView, slots: Sequence[SlotValue], *, now: datetime
) -> CounterEffects:
    """Candidate submits the one Counter_Proposal (4.1 to 4.5)."""
    if request.status is _R.COUNTERED or request.slots_of(SlotOrigin.COUNTER):
        raise SchedulingConflict(
            "counter_proposal_exists",
            "A counter-proposal already exists for this request.",
            current_status=request.status.value,
        )
    if request.status is not _R.PROPOSED:
        raise _request_conflict(request, "The scheduling request is not open for a counter.")
    raise_if_problems(_slots_problems(slots, now=now, min_count=MIN_COUNTER_SLOTS))
    return CounterEffects(
        event_type=TimelineEventType.COUNTER_PROPOSED,
        detail=_detail(request.id, request.replaces_meeting_id),
        request_id=request.id,
        request_status=_R.COUNTERED,
        counter_slots=tuple(slots),
        notify=(Notify("counter_proposed", "admin"),),
    )


def decide_counter_accept(
    record: RecordView,
    request: RequestView,
    replaced: MeetingView | None,
    slot_id: uuid.UUID,
    *,
    now: datetime,
    new_meeting_id: uuid.UUID,
) -> Effects:
    """HL_Admin accepts one counter-proposed Slot (4.6, 4.8, 4.9)."""
    if request.status is not _R.COUNTERED:
        raise _request_conflict(request, "The scheduling request holds no counter-proposal.")
    slot = _pick_slot(request, slot_id, SlotOrigin.COUNTER)
    if not is_selectable(slot.value, now=now):
        raise SchedulingConflict("slot_unavailable", "The selected slot is no longer available.")
    return _confirm(
        record, request, replaced, slot, now=now, new_meeting_id=new_meeting_id, counter=True
    )


def decide_counter_reject(request: RequestView) -> Effects:
    """HL_Admin rejects the Counter_Proposal; the request becomes Unresolved (4.7, 5.7)."""
    if request.status is not _R.COUNTERED:
        raise _request_conflict(request, "The scheduling request holds no counter-proposal.")
    return Effects(
        event_type=TimelineEventType.COUNTER_REJECTED,
        detail=_detail(request.id, request.replaces_meeting_id),
        request_id=request.id,
        request_status=_R.UNRESOLVED,
        notify=(Notify("counter_rejected", "candidate"),),
    )


# Reschedule request, cancel and outcome.


def decide_reschedule_request(
    meeting: MeetingView, *, now: datetime, reason: str | None
) -> RescheduleRequestEffects:
    """Candidate asks to reschedule; the Meeting stays Confirmed (5.2, 5.3, 5.6)."""
    if meeting.status is not _M.CONFIRMED or meeting.start <= now:
        raise SchedulingConflict(
            "meeting_not_reschedulable",
            "The meeting can no longer be rescheduled.",
            current_status=meeting.status.value,
        )
    return RescheduleRequestEffects(
        event_type=TimelineEventType.RESCHEDULE_REQUESTED,
        detail=_detail(meeting.request_id, meeting.id, meeting.start),
        meeting_id=meeting.id,
        reason=normalize_reason(reason),
        notify=(Notify("reschedule_requested", "admin"),),
    )


def decide_cancel(
    meeting: MeetingView,
    record: RecordView,
    open_request: RequestView | None,
    *,
    now: datetime,
    reason: str | None,
) -> CancelEffects:
    """Cancel a future Confirmed Meeting and send the record back to review (6.1 to 6.5)."""
    if meeting.status is not _M.CONFIRMED or meeting.start <= now:
        raise SchedulingConflict(
            "meeting_not_cancellable",
            "The meeting cannot be cancelled.",
            current_status=meeting.status.value,
        )
    _LIFECYCLE.transition(
        record.lifecycle_state, _S.UNDER_REVIEW, cause=TransitionCause.MEETING_CANCELLED
    )
    normalized = normalize_reason(reason)
    # A stale open replacement could otherwise be "confirmed" onto a cancelled Meeting.
    withdraw = (
        open_request.id
        if open_request is not None and open_request.replaces_meeting_id == meeting.id
        else None
    )
    return CancelEffects(
        event_type=TimelineEventType.MEETING_CANCELLED,
        detail=_detail(meeting.request_id, meeting.id, meeting.start),
        request_id=meeting.request_id,
        request_status=_R.CANCELLED,
        meeting_id=meeting.id,
        meeting_status=_M.CANCELLED,
        meeting_sequence=meeting.ics_sequence + 1,
        lifecycle_target=_S.UNDER_REVIEW,
        lifecycle_cause=TransitionCause.MEETING_CANCELLED,
        withdraw_request_id=withdraw,
        cancel_reminders=True,
        reason=normalized,
        notify=(
            Notify("meeting_cancelled", "candidate", True),
            Notify("meeting_cancelled", "admin", True),
        ),
    )


def decide_outcome(
    meeting: MeetingView,
    record: RecordView,
    *,
    now: datetime,
    decision: str,
    write_up: str,
    decline_message: str | None,
) -> OutcomeEffects:
    """Record the outcome of a held Meeting: approve or decline, never automatic (10.1 to 10.7)."""
    if meeting.has_outcome or meeting.status is _M.COMPLETED:
        raise SchedulingConflict(
            "outcome_exists",
            "An outcome is already recorded for this meeting.",
            current_status=meeting.status.value,
        )
    if meeting.status is not _M.CONFIRMED:
        raise SchedulingConflict(
            "scheduling_request_status_conflict",
            "No outcome can be recorded for this meeting.",
            current_status=meeting.status.value,
        )
    outcome, problems = validate_outcome(decision, write_up, decline_message)
    raise_if_problems(problems)
    assert outcome is not None
    if meeting.start > now:
        raise SchedulingConflict(
            "meeting_not_started",
            "The meeting has not started yet.",
            current_status=meeting.status.value,
        )
    target = _S.APPROVED_ACTIVE if outcome.decision is OutcomeDecision.APPROVE else _S.DECLINED
    _LIFECYCLE.transition(record.lifecycle_state, target)
    detail = _detail(meeting.request_id, meeting.id, meeting.start)
    detail["decision"] = outcome.decision.value
    return OutcomeEffects(
        event_type=TimelineEventType.MEETING_OUTCOME_RECORDED,
        detail=detail,
        meeting_id=meeting.id,
        meeting_status=_M.COMPLETED,
        lifecycle_target=target,
        cancel_reminders=True,
        outcome=outcome,
    )


# Queries.


def pending_outcome_predicate(meeting: MeetingView, now: datetime) -> bool:
    """Confirmed, started and without an outcome (10.13)."""
    return meeting.status is _M.CONFIRMED and meeting.start <= now and not meeting.has_outcome


def day_window(day: date, utc_offset_minutes: int) -> tuple[datetime, datetime]:
    """``[day 00:00, day 24:00)`` at a fixed UTC offset, as UTC instants (10.14)."""
    if not MIN_UTC_OFFSET_MINUTES <= utc_offset_minutes <= MAX_UTC_OFFSET_MINUTES:
        raise ValidationFailed(
            f"The UTC offset must be between {MIN_UTC_OFFSET_MINUTES} and "
            f"{MAX_UTC_OFFSET_MINUTES} minutes.",
            field="utc_offset_minutes",
        )
    start = datetime.combine(day, time(0), tzinfo=UTC) - timedelta(minutes=utc_offset_minutes)
    return start, start + timedelta(days=1)
