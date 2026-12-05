"""ORM models. Importing this package registers every table on ``Base.metadata``."""

from app.models.duplicate_flag import DuplicateFlag
from app.models.email_delivery import EmailDeliveryRecord
from app.models.external_company import ExternalCompany
from app.models.external_job import ExternalJob
from app.models.external_job_history import ExternalJobPresenceHistory, ExternalJobReviewHistory
from app.models.external_job_version import ExternalJobVersion
from app.models.external_source import ExternalSource
from app.models.external_source_audit import ExternalSourceAudit
from app.models.ingestion_run import IngestionRun
from app.models.job import Job
from app.models.job_edit_audit import JobEditAudit
from app.models.job_skill import JobSkill
from app.models.job_status_history import JobStatusHistory
from app.models.referrer_thread import ReferrerThread, ReferrerThreadEvent, ReferrerThreadMessage
from app.models.source_approval import SourceApproval
from app.models.source_run import SourceRun
from app.models.thread_notification import (
    ReferrerThreadNotificationPending,
    ReferrerThreadNotificationState,
)

__all__ = [
    "DuplicateFlag",
    "EmailDeliveryRecord",
    "ExternalCompany",
    "ExternalJob",
    "ExternalJobPresenceHistory",
    "ExternalJobReviewHistory",
    "ExternalJobVersion",
    "ExternalSource",
    "ExternalSourceAudit",
    "IngestionRun",
    "Job",
    "JobEditAudit",
    "JobSkill",
    "JobStatusHistory",
    "ReferrerThread",
    "ReferrerThreadEvent",
    "ReferrerThreadMessage",
    "ReferrerThreadNotificationPending",
    "ReferrerThreadNotificationState",
    "SourceApproval",
    "SourceRun",
]
