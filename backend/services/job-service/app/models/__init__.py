"""ORM models. Importing this package registers every table on ``Base.metadata``."""

from app.models.email_delivery import EmailDeliveryRecord
from app.models.job import Job
from app.models.job_edit_audit import JobEditAudit
from app.models.job_skill import JobSkill
from app.models.job_status_history import JobStatusHistory
from app.models.referrer_thread import ReferrerThread, ReferrerThreadEvent, ReferrerThreadMessage
from app.models.thread_notification import (
    ReferrerThreadNotificationPending,
    ReferrerThreadNotificationState,
)

__all__ = [
    "EmailDeliveryRecord",
    "Job",
    "JobEditAudit",
    "JobSkill",
    "JobStatusHistory",
    "ReferrerThread",
    "ReferrerThreadEvent",
    "ReferrerThreadMessage",
    "ReferrerThreadNotificationPending",
    "ReferrerThreadNotificationState",
]
