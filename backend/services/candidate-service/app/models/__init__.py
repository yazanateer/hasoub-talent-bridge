"""ORM models. Importing this package registers every table on ``Base.metadata``."""

from app.models.candidate_record import CandidateRecord
from app.models.candidate_timeline import CandidateTimelineEntry
from app.models.confirmed_cv_facts import ConfirmedCvFacts
from app.models.cv_document import CvDocument
from app.models.cv_version import CvVersion
from app.models.email_delivery import EmailDeliveryRecord
from app.models.meeting import Meeting, MeetingOutcome, MeetingRescheduleRequest
from app.models.meeting_reminder import MeetingReminder
from app.models.scheduling_request import SchedulingRequest, SchedulingSlot

__all__ = [
    "CandidateRecord",
    "CandidateTimelineEntry",
    "ConfirmedCvFacts",
    "CvDocument",
    "CvVersion",
    "EmailDeliveryRecord",
    "Meeting",
    "MeetingOutcome",
    "MeetingReminder",
    "MeetingRescheduleRequest",
    "SchedulingRequest",
    "SchedulingSlot",
]
