"""Reminder planning and the dispatch decision. Pure: no I/O.

A Reminder is planned per party when a Meeting is confirmed or rescheduled, and
decided again at send time against the current Meeting and record, so a
cancelled, completed, moved or started Meeting never gets one (8.4, 8.5).
"""

import enum
import math
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.models.enums import LifecycleState, MeetingStatus, ReminderParty
from app.services.scheduling_rules import MeetingView, RecordView

MIN_LEAD, MAX_LEAD, DEFAULT_LEAD = timedelta(minutes=1), timedelta(days=30), timedelta(hours=24)


def resolve_reminder_lead(raw: str | None) -> timedelta:
    """REMINDER_LEAD_TIME_MINUTES as text; anything absent or invalid is 24 hours (8.2)."""
    try:
        minutes = float(raw) if raw is not None else math.nan
    except ValueError:
        minutes = math.nan
    if not math.isfinite(minutes):
        return DEFAULT_LEAD
    lead = timedelta(minutes=minutes)
    return lead if MIN_LEAD <= lead <= MAX_LEAD else DEFAULT_LEAD


@dataclass(frozen=True)
class ReminderPlan:
    meeting_id: uuid.UUID
    party: ReminderParty
    recipient_account_id: str
    start: datetime
    due_at: datetime


def plan_reminders(
    *,
    meeting_id: uuid.UUID,
    start: datetime,
    now: datetime,
    lead: timedelta,
    candidate_id: str,
    admin_id: str,
) -> list[ReminderPlan]:
    """One plan per party due at ``start - lead``; none when less than ``lead`` remains (8.6)."""
    if start - now < lead:
        return []
    due_at = start - lead
    return [
        ReminderPlan(meeting_id, ReminderParty.CANDIDATE, candidate_id, start, due_at),
        ReminderPlan(meeting_id, ReminderParty.ADMIN, admin_id, start, due_at),
    ]


@dataclass(frozen=True)
class ReminderRowView:
    id: uuid.UUID
    meeting_id: uuid.UUID
    party: ReminderParty
    recipient_account_id: str
    start: datetime
    due_at: datetime


class DispatchDecision(enum.StrEnum):
    NOT_YET = "not_yet"
    SEND = "send"
    SKIP = "skip"


def decide_dispatch(
    row: ReminderRowView, meeting: MeetingView, record: RecordView, *, now: datetime
) -> DispatchDecision:
    """SEND only for a due Reminder of a Confirmed, unmoved, not-started Meeting."""
    if now < row.due_at:
        return DispatchDecision.NOT_YET
    if (
        meeting.status is not MeetingStatus.CONFIRMED
        or meeting.start != row.start
        or now >= meeting.start
        # An admin approved or declined directly while the Meeting stayed Confirmed.
        or record.lifecycle_state is not LifecycleState.ONE_ON_ONE_SCHEDULED
    ):
        return DispatchDecision.SKIP
    return DispatchDecision.SEND
