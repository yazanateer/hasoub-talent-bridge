"""The two candidate file shapes (candidate-file-and-admin-notes, Requirements 1 to 4).

``CandidateFileAdmin`` and ``CandidateFileSelf`` are unrelated models, never one
shape with fields blanked out. ``CandidateFileSelf`` is composed only of the
Candidate-facing ``*Self`` shapes, so no admin-internal field can reach it by
accident (4.1, 4.3); a test walks its JSON schema against
``app/schemas/visibility.py``. Neither shape carries a storage reference or an
internal service address (2.8).
"""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.schemas.admin_note import AdminNoteOut
from app.schemas.candidate import CandidateRecordAdmin, CandidateRecordSelf
from app.schemas.cv import CvDocumentSelf, CvVersionAdmin
from app.schemas.deletion import DeletionRequestAdmin, DeletionRequestSelf
from app.schemas.timeline import TimelineEntryAdmin, TimelineEntrySelf


class CandidateFileCvVersionAdmin(CvVersionAdmin):
    # False when the Original_File cannot be found or checked in object storage (2.7).
    file_available: bool


class CandidateFileCvAdmin(BaseModel):
    """CV information; empty versions and null facts when no CV was uploaded."""

    current_version_id: uuid.UUID | None
    # Confirmed_CV_Facts only, never an unconfirmed extraction (2.2 to 2.4).
    current_facts: dict[str, str] | None
    current_facts_version_id: uuid.UUID | None
    # Newest first.
    versions: list[CandidateFileCvVersionAdmin]


class _FileThreadSummary(BaseModel):
    """Exactly the four summary fields of a Candidate_Thread (threads 5.1, 5.2).

    No author id, Message body or HL identity: bodies are read through the thread
    endpoints.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    subject: str
    last_message_at: datetime
    message_count: int


class FileThreadSummaryAdmin(_FileThreadSummary):
    pass


class FileThreadSummarySelf(_FileThreadSummary):
    pass


class CandidateFileAdmin(BaseModel):
    record: CandidateRecordAdmin
    cv: CandidateFileCvAdmin
    # Both tiers, each labelled, oldest first (5.6).
    notes: list[AdminNoteOut]
    timeline: list[TimelineEntryAdmin]
    # The open request, else the latest one; null when none was ever made.
    deletion_request: DeletionRequestAdmin | None
    # Last-Message time newest first, id ascending; empty when there are none (threads 5.1).
    threads: list[FileThreadSummaryAdmin]


class CandidateFileSelf(BaseModel):
    # lifecycle_state and the decline message live on the profile (3.1, 3.7).
    profile: CandidateRecordSelf
    cv: CvDocumentSelf | None
    # Allow-listed entries only (4.4).
    timeline: list[TimelineEntrySelf]
    # Present only while a request is Requested, Erasing or Completed_Pending_Downstream (3.8).
    deletion_request: DeletionRequestSelf | None
    # Candidate-visible section: the Candidate's own Threads only (threads 5.2).
    threads: list[FileThreadSummarySelf]
