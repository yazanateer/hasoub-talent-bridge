"""Projections: the only shapes in which other services' data reaches the Assistant.

Each projection declares an allowlist of fields. Pydantic ignores every field a
response carries that is not declared here, so a note, a one-on-one write-up, an
outcome, a decline reason or a deletion request never exists in this service's
memory past the HTTP client (ai-help-assistant 2.4, 2.7). Contact details are
left out as well: no Answer needs them.

Adding a field is a deliberate, reviewed change: tests/schemas/test_assistant_context.py
pins every projection's field names.
"""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class _Projection(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


# --- candidate-service, the Candidate's own view -------------------------------------


class CandidateSelf(_Projection):
    """``GET /candidates/me``."""

    id: uuid.UUID
    lifecycle_state: str
    full_name: str
    location: str
    years_experience: int
    desired_title: str | None
    key_skills: list[str] | None
    preferred_languages: list[str] | None
    updated_at: datetime


class CvVersionStatus(_Projection):
    parse_status: str
    uploaded_at: datetime
    is_current: bool
    confirmed_at: datetime | None


class CvSelf(_Projection):
    """``GET /candidates/me/cv``: confirmed facts and where each version stands."""

    current_facts: dict[str, str] | None
    versions: list[CvVersionStatus]


class Slot(_Projection):
    start: datetime
    duration_minutes: int


class MeetingFormat(_Projection):
    kind: str


class MeetingSelf(_Projection):
    status: str
    start: datetime
    duration_minutes: int
    format: MeetingFormat


class SchedulingSelf(_Projection):
    """``GET /candidates/me/scheduling-request``."""

    status: str
    slots: list[Slot]
    counter_slots: list[Slot]
    format: MeetingFormat
    meeting: MeetingSelf | None


class ThreadSummary(_Projection):
    """One thread in ``GET /candidates/me/threads``: titles and activity, never bodies."""

    id: uuid.UUID
    subject: str
    last_message_at: datetime
    message_count: int


class ThreadPage(_Projection):
    items: list[ThreadSummary]


# --- candidate-service, the HL_Admin view --------------------------------------------


class CandidateListItem(_Projection):
    """One record in ``GET /admin/candidates`` and ``GET /admin/review-queue``."""

    id: uuid.UUID
    lifecycle_state: str
    full_name: str
    location: str
    years_experience: int
    desired_title: str | None
    created_at: datetime
    updated_at: datetime


class CandidatePage(_Projection):
    items: list[CandidateListItem]
    total: int


class MeetingAdmin(_Projection):
    """One meeting in ``GET /admin/meetings`` and ``/admin/meetings/pending-outcome``.

    No ``outcome`` (it holds the one-on-one write-up), no reschedule or cancel
    reasons, no owner identifiers.
    """

    id: uuid.UUID
    record_id: uuid.UUID
    status: str
    start: datetime
    duration_minutes: int
    format: MeetingFormat


class FileRecord(_Projection):
    id: uuid.UUID
    lifecycle_state: str
    full_name: str
    location: str
    years_experience: int
    desired_title: str | None
    key_skills: list[str] | None
    preferred_languages: list[str] | None
    created_at: datetime
    updated_at: datetime


class FileCv(_Projection):
    current_facts: dict[str, str] | None


class FileTimelineEntry(_Projection):
    """Kind and date of an event only; ``detail`` and ``actor_id`` are not read."""

    event_type: str
    to_state: str | None
    created_at: datetime


class CandidateFileForAssistant(_Projection):
    """``GET /admin/candidates/{id}/file``, which also records the admin's file view.

    The response carries ``notes`` (both tiers), ``deletion_request`` and thread
    summaries; none of them is declared here, so none of them is kept.
    """

    record: FileRecord
    cv: FileCv
    timeline: list[FileTimelineEntry]
