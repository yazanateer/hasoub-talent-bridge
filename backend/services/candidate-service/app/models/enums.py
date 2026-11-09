import enum


class LifecycleState(enum.StrEnum):
    """The six candidate lifecycle states (Requirement 3.1)."""

    REGISTERED = "Registered"
    UNDER_REVIEW = "Under_Review"
    ONE_ON_ONE_SCHEDULED = "One_on_One_Scheduled"
    APPROVED_ACTIVE = "Approved_Active"
    PLACED = "Placed"
    DECLINED = "Declined"


class TimelineEventType(enum.StrEnum):
    REGISTERED = "registered"
    REREGISTERED = "re_registered"
    MOVED_TO_REVIEW = "moved_to_review"
    # Modeled here; driven by one-on-one-scheduling (spec 5).
    SCHEDULED_ONE_ON_ONE = "scheduled_one_on_one"
    APPROVED = "approved"
    DECLINED = "declined"
    # Modeled here; driven by applications-external-flow (spec 8).
    PLACED = "placed"
    # CV events (cv-upload-and-parsing); recorded in the parse-status columns.
    CV_UPLOADED = "cv_uploaded"
    CV_REUPLOADED = "cv_reuploaded"
    CV_PARSING = "cv_parsing"
    CV_PARSED = "cv_parsed"
    CV_PARSE_FAILED = "cv_parse_failed"
    CV_CONFIRMED = "cv_confirmed"
    # Matching events (matching-and-scoring); written by ai-matching-service through
    # the internal matching contract when an HL_Admin recommends a candidate whose
    # band for a job is below Recommended (PRD A7).
    MATCH_OVERRIDE_RECOMMENDED = "match_override_recommended"


class ParseStatus(enum.StrEnum):
    """The observable processing state of a CV_Version (cv-upload-and-parsing 6.1)."""

    UPLOADED = "Uploaded"
    PARSING = "Parsing"
    PARSED = "Parsed"
    CONFIRMED = "Confirmed"
    FAILED = "Failed"
