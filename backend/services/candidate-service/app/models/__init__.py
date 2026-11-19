"""ORM models. Importing this package registers every table on ``Base.metadata``,
except ``admin_note_human_only``.

``HumanOnlyNote`` is deliberately left out: every ``app.models.*`` import runs this
file, and modules on the AI side of the import wall (clients, the AI notes
contract) must not reach the human-only model even transitively
(candidate-file-and-admin-notes, Requirement 6). alembic/env.py imports it
explicitly.
"""

from app.models.ai_usable_note import AiUsableNote
from app.models.candidate_record import CandidateRecord
from app.models.candidate_thread import CandidateThread, CandidateThreadMessage
from app.models.candidate_timeline import CandidateTimelineEntry
from app.models.confirmed_cv_facts import ConfirmedCvFacts
from app.models.cv_document import CvDocument
from app.models.cv_version import CvVersion
from app.models.declined_retention import DeclinedErasureRetention
from app.models.deletion_request import DeletionRequest
from app.models.email_delivery import EmailDeliveryRecord
from app.models.erasure_tombstone import ErasureTombstone
from app.models.file_view_audit import FileViewAuditEntry
from app.models.meeting import Meeting, MeetingOutcome, MeetingRescheduleRequest
from app.models.meeting_reminder import MeetingReminder
from app.models.scheduling_request import SchedulingRequest, SchedulingSlot
from app.models.thread_notification import (
    ThreadNotificationPendingMessage,
    ThreadNotificationState,
)

__all__ = [
    "AiUsableNote",
    "CandidateRecord",
    "CandidateThread",
    "CandidateThreadMessage",
    "CandidateTimelineEntry",
    "ConfirmedCvFacts",
    "CvDocument",
    "CvVersion",
    "DeclinedErasureRetention",
    "DeletionRequest",
    "EmailDeliveryRecord",
    "ErasureTombstone",
    "FileViewAuditEntry",
    "Meeting",
    "MeetingOutcome",
    "MeetingReminder",
    "MeetingRescheduleRequest",
    "SchedulingRequest",
    "SchedulingSlot",
    "ThreadNotificationPendingMessage",
    "ThreadNotificationState",
]
