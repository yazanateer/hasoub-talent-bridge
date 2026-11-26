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
from datetime import date, datetime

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


# --- job-service ----------------------------------------------------------------------


class OpenJob(_Projection):
    """One job in ``GET /candidate/jobs``: what a Candidate sees when browsing."""

    id: uuid.UUID
    title: str
    company_name: str
    location: str
    is_remote: bool
    employment_type: str
    seniority: str
    required_skills: list[str]
    nice_to_have_skills: list[str]
    expiry_date: date
    referral_available: bool


class OpenJobPage(_Projection):
    items: list[OpenJob]


class ReferralCount(_Projection):
    available: bool
    count: int | None


class ReferrerJob(_Projection):
    """One job in ``GET /referrer/jobs``: the Referrer's own job and its count only."""

    id: uuid.UUID
    title: str
    company_name: str
    status: str
    is_open: bool
    expiry_date: date
    referral_count: ReferralCount


class ReferrerJobPage(_Projection):
    items: list[ReferrerJob]


class AdminJob(_Projection):
    """One job in ``GET /admin/jobs``."""

    id: uuid.UUID
    title: str
    company_name: str
    source: str
    status: str
    is_open: bool
    expiry_date: date
    created_at: datetime


class AdminJobPage(_Projection):
    items: list[AdminJob]


class ReferrerThreadPage(_Projection):
    """``GET /referrer/threads``: titles and activity, never bodies."""

    items: list[ThreadSummary]


# --- application-service --------------------------------------------------------------


class ApplicationJob(_Projection):
    title: str
    company_name: str
    is_open: bool


class OwnApplication(_Projection):
    """One application in ``GET /candidate/applications``."""

    id: uuid.UUID
    job_id: uuid.UUID
    status: str
    status_changed_at: datetime
    job: ApplicationJob | None


class OwnApplicationPage(_Projection):
    items: list[OwnApplication]


class ApplicationCandidate(_Projection):
    record_id: uuid.UUID
    full_name: str
    lifecycle_state: str


class AdminApplication(_Projection):
    """One application in ``GET /admin/applications``; no actor or account ids."""

    id: uuid.UUID
    job_id: uuid.UUID
    status: str
    needs_attention: bool
    status_changed_at: datetime
    job: ApplicationJob | None
    candidate: ApplicationCandidate | None


class AdminApplicationPage(_Projection):
    items: list[AdminApplication]
    active_count: int


# --- identity-service -----------------------------------------------------------------


class ReferrerSelf(_Projection):
    """``GET /referrers/me/profile``."""

    full_name: str
    company_name: str
    job_title: str
    approval_state: str
    updated_at: datetime


class ReferrerAwaiting(_Projection):
    """One profile in ``GET /admin/referrers/queue``; no email, no decision ids."""

    account_id: uuid.UUID
    full_name: str
    company_name: str
    job_title: str
    approval_state: str
    created_at: datetime
