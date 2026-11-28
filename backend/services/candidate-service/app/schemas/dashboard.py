"""Admin dashboard response schemas (admin-dashboard-and-analytics, "Data Models").

HL_Admin only. No schema has a field for a contact detail, an admin note, a
one-on-one write-up, a meeting link or address, or an internal assessment
(7.4, 6.8): names, states, dates and counts only.
"""

import uuid
from datetime import date, datetime

from pydantic import BaseModel

from app.models.enums import LifecycleState, MeetingFormat


class QueueCandidate(BaseModel):
    record_id: uuid.UUID
    full_name: str
    waiting_since: datetime  # entry into Registered (1.4)


class InactiveCandidate(BaseModel):
    record_id: uuid.UUID
    full_name: str
    last_activity_at: datetime | None
    days: int  # since last activity, or since entering Approved_Active


class TodayMeeting(BaseModel):
    meeting_id: uuid.UUID
    record_id: uuid.UUID
    candidate_name: str
    start: datetime
    duration_minutes: int
    format: MeetingFormat  # kind only; never the link or address
    owner_admin_account_id: str


class PipelineItem(BaseModel):
    record_id: uuid.UUID
    full_name: str
    lifecycle_state: LifecycleState
    entered_state_at: datetime
    last_activity_at: datetime | None
    activity_partial: bool  # application activity could not be read


class PipelinePage(BaseModel):
    items: list[PipelineItem]
    next_cursor: str | None


class PipelineCounts(BaseModel):
    # Every state shown is present, zero included; Declined only when asked for.
    counts: dict[LifecycleState, int]


class Period(BaseModel):
    start: date  # inclusive, Business_Day_Timezone
    end: date  # inclusive


class MonthCount(BaseModel):
    month: str  # "YYYY-MM"
    placed: int


class CandidateAnalytics(BaseModel):
    period: Period
    by_state: dict[LifecycleState, int]
    placed_per_month: list[MonthCount]  # every month of the period, zero included
    median_days_to_placed: float | None  # null below MIN_MEDIAN_SAMPLE (6.9)
    placements_in_period: int
