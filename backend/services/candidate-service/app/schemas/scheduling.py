"""One-on-one scheduling request bodies and role-specific response shapes.

Request models check types only; counts, ranges, overlaps and formats are
checked by app/services/slots.py so one response names every offending field.

Candidate-facing (``*Self``) and HL_Admin-facing (``*Admin``) responses are
separate classes. No ``*Self`` class defines a field for the Meeting_Outcome or
its write-up, blanked or otherwise (one-on-one-scheduling 2.5, 13.8). Every
instant serializes in UTC with a ``Z`` suffix (2.2).
"""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, PlainSerializer

from app.models.enums import (
    MeetingFormat,
    MeetingStatus,
    OutcomeDecision,
    SchedulingRequestStatus,
    SlotOrigin,
)
from app.models.meeting import Meeting, MeetingOutcome, MeetingRescheduleRequest
from app.models.scheduling_request import SchedulingRequest, SchedulingSlot


def _utc_z(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


UtcInstant = Annotated[datetime, PlainSerializer(_utc_z, return_type=str)]

# Request bodies.


class SlotIn(BaseModel):
    # Any UTC offset is accepted and normalized to UTC; a naive time is rejected.
    start: AwareDatetime
    duration_minutes: int


class MeetingFormatIn(BaseModel):
    kind: Literal["video", "phone", "in_person"]
    detail: str


class SlotProposalIn(BaseModel):
    slots: list[SlotIn]
    format: MeetingFormatIn


class CounterProposalIn(BaseModel):
    slots: list[SlotIn]


class SelectSlotIn(BaseModel):
    slot_id: uuid.UUID


class ReasonIn(BaseModel):
    reason: str | None = None


class OutcomeIn(BaseModel):
    # Plain text so an unknown decision is reported by name with the other fields.
    decision: str
    write_up: str
    decline_message: str | None = None


# Candidate-facing responses.


class SlotSelf(BaseModel):
    id: uuid.UUID
    start: UtcInstant
    duration_minutes: int


class MeetingFormatSelf(BaseModel):
    kind: MeetingFormat
    detail: str


class MeetingSelf(BaseModel):
    id: uuid.UUID
    status: MeetingStatus
    start: UtcInstant
    duration_minutes: int
    format: MeetingFormatSelf
    # The trimmed reason given by whoever cancelled (6.7); not Internal_Content.
    cancel_reason: str | None


class SchedulingRequestSelf(BaseModel):
    id: uuid.UUID
    status: SchedulingRequestStatus
    slots: list[SlotSelf]
    counter_slots: list[SlotSelf]
    format: MeetingFormatSelf
    meeting: MeetingSelf | None
    # The confirmed Meeting this request would move, while it is open.
    replaces_meeting: MeetingSelf | None


# HL_Admin-facing responses.


class SlotAdmin(BaseModel):
    id: uuid.UUID
    origin: SlotOrigin
    start: UtcInstant
    duration_minutes: int


class MeetingFormatAdmin(BaseModel):
    kind: MeetingFormat
    detail: str


class RescheduleRequestAdmin(BaseModel):
    id: uuid.UUID
    requested_by_account_id: str
    reason: str | None
    requested_at: UtcInstant


class MeetingOutcomeAdmin(BaseModel):
    decision: OutcomeDecision
    write_up: str
    recorded_by_account_id: str
    recorded_at: UtcInstant


class MeetingAdmin(BaseModel):
    id: uuid.UUID
    record_id: uuid.UUID
    status: MeetingStatus
    start: UtcInstant
    duration_minutes: int
    format: MeetingFormatAdmin
    owner_admin_account_id: str
    cancel_reason: str | None
    cancelled_by_role: str | None
    reschedule_requests: list[RescheduleRequestAdmin]
    outcome: MeetingOutcomeAdmin | None


class SchedulingRequestAdmin(BaseModel):
    id: uuid.UUID
    record_id: uuid.UUID
    status: SchedulingRequestStatus
    proposed_by: str
    slots: list[SlotAdmin]
    format: MeetingFormatAdmin
    meeting: MeetingAdmin | None
    replaces_meeting_id: uuid.UUID | None
    created_at: UtcInstant
    # Set on the propose response only: whether the Candidate's email went out (1.13).
    notification_delivered: bool | None = None


# Builders from persisted rows.


def slot_self(slot: SchedulingSlot) -> SlotSelf:
    return SlotSelf(id=slot.id, start=slot.start_utc, duration_minutes=slot.duration_minutes)


def meeting_self(meeting: Meeting) -> MeetingSelf:
    return MeetingSelf(
        id=meeting.id,
        status=meeting.status,
        start=meeting.start_utc,
        duration_minutes=meeting.duration_minutes,
        format=MeetingFormatSelf(kind=meeting.meeting_format, detail=meeting.format_detail),
        cancel_reason=meeting.cancel_reason,
    )


def request_self(
    request: SchedulingRequest, meeting: Meeting | None, replaces: Meeting | None
) -> SchedulingRequestSelf:
    return SchedulingRequestSelf(
        id=request.id,
        status=request.status,
        slots=[slot_self(s) for s in request.slots if s.origin is SlotOrigin.PROPOSAL],
        counter_slots=[slot_self(s) for s in request.slots if s.origin is SlotOrigin.COUNTER],
        format=MeetingFormatSelf(kind=request.meeting_format, detail=request.format_detail),
        meeting=meeting_self(meeting) if meeting is not None else None,
        replaces_meeting=meeting_self(replaces) if replaces is not None else None,
    )


def meeting_admin(
    meeting: Meeting,
    reschedule_requests: Sequence[MeetingRescheduleRequest],
    outcome: MeetingOutcome | None,
) -> MeetingAdmin:
    return MeetingAdmin(
        id=meeting.id,
        record_id=meeting.record_id,
        status=meeting.status,
        start=meeting.start_utc,
        duration_minutes=meeting.duration_minutes,
        format=MeetingFormatAdmin(kind=meeting.meeting_format, detail=meeting.format_detail),
        owner_admin_account_id=meeting.owner_admin_account_id,
        cancel_reason=meeting.cancel_reason,
        cancelled_by_role=meeting.cancelled_by_role,
        reschedule_requests=[
            RescheduleRequestAdmin(
                id=r.id,
                requested_by_account_id=r.requested_by_account_id,
                reason=r.reason,
                requested_at=r.requested_at,
            )
            for r in reschedule_requests
        ],
        outcome=(
            MeetingOutcomeAdmin(
                decision=outcome.decision,
                write_up=outcome.write_up,
                recorded_by_account_id=outcome.recorded_by_account_id,
                recorded_at=outcome.recorded_at,
            )
            if outcome is not None
            else None
        ),
    )


def request_admin(
    request: SchedulingRequest,
    meeting: MeetingAdmin | None,
    *,
    notification_delivered: bool | None = None,
) -> SchedulingRequestAdmin:
    return SchedulingRequestAdmin(
        id=request.id,
        record_id=request.record_id,
        status=request.status,
        proposed_by=request.proposed_by_account_id,
        slots=[
            SlotAdmin(
                id=s.id, origin=s.origin, start=s.start_utc, duration_minutes=s.duration_minutes
            )
            for s in request.slots
        ],
        format=MeetingFormatAdmin(kind=request.meeting_format, detail=request.format_detail),
        meeting=meeting,
        replaces_meeting_id=request.replaces_meeting_id,
        created_at=request.created_at,
        notification_delivered=notification_delivered,
    )
