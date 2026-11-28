"""ORM models. Importing this package registers every table on ``Base.metadata``."""

from app.models.assistant_usage import AssistantUsage
from app.models.candidate_snapshot import CandidateSnapshot
from app.models.cv_guidance import CvGuidance
from app.models.email_delivery import EmailDeliveryRecord
from app.models.erased_cv_version import ErasedCvVersion
from app.models.insights import (
    CommunitySkillStat,
    CourseLink,
    CourseLinkEvent,
    CourseLinkEventImmutable,
    InsightsRun,
)
from app.models.job_alert import (
    ALERT_STATES,
    BASELINE_DATE,
    ITEM_STATES,
    JobAlert,
    JobAlertItem,
    JobAlertRun,
    JobAlertSetting,
)
from app.models.job_snapshot import JobSnapshot
from app.models.match_result import MatchResult
from app.models.match_task import MatchTask
from app.models.matching_enums import (
    EMBEDDING_COLUMN_DIMENSION,
    Band,
    MatchTaskKind,
    MatchTaskStatus,
)
from app.models.model_invocation import ModelInvocation
from app.models.parse_job import ParseJob, ParseJobStatus
from app.models.raw_extraction import RawExtraction
from app.models.shortlist import JobShortlist, OverrideLog, OverrideLogImmutable
from app.models.structured_extraction import ExtractedField, StructuredExtraction

__all__ = [
    "ALERT_STATES",
    "BASELINE_DATE",
    "ITEM_STATES",
    "JobAlert",
    "JobAlertItem",
    "JobAlertRun",
    "JobAlertSetting",
    "EMBEDDING_COLUMN_DIMENSION",
    "AssistantUsage",
    "Band",
    "CandidateSnapshot",
    "CommunitySkillStat",
    "CourseLink",
    "CourseLinkEvent",
    "CourseLinkEventImmutable",
    "CvGuidance",
    "EmailDeliveryRecord",
    "ErasedCvVersion",
    "ExtractedField",
    "InsightsRun",
    "JobShortlist",
    "JobSnapshot",
    "MatchResult",
    "MatchTask",
    "MatchTaskKind",
    "MatchTaskStatus",
    "ModelInvocation",
    "OverrideLog",
    "OverrideLogImmutable",
    "ParseJob",
    "ParseJobStatus",
    "RawExtraction",
    "StructuredExtraction",
]
