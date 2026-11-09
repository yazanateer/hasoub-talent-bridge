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
    # Modeled by spec 2. one-on-one-scheduling records its lifecycle changes on the
    # scheduling entries below (slot_accepted, counter_accepted, ...) instead.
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
    # Scheduling events (one-on-one-scheduling 12.1); from/to_state are set only
    # when the action changed the Lifecycle_State.
    SLOT_PROPOSED = "slot_proposed"
    PROPOSAL_WITHDRAWN = "proposal_withdrawn"
    SLOT_ACCEPTED = "slot_accepted"
    COUNTER_PROPOSED = "counter_proposed"
    COUNTER_ACCEPTED = "counter_accepted"
    COUNTER_REJECTED = "counter_rejected"
    RESCHEDULE_REQUESTED = "reschedule_requested"
    MEETING_RESCHEDULED = "meeting_rescheduled"
    MEETING_CANCELLED = "meeting_cancelled"
    MEETING_OUTCOME_RECORDED = "meeting_outcome_recorded"


class ParseStatus(enum.StrEnum):
    """The observable processing state of a CV_Version (cv-upload-and-parsing 6.1)."""

    UPLOADED = "Uploaded"
    PARSING = "Parsing"
    PARSED = "Parsed"
    CONFIRMED = "Confirmed"
    FAILED = "Failed"


class SchedulingRequestStatus(enum.StrEnum):
    """One attempt to agree a one-on-one time (one-on-one-scheduling glossary)."""

    PROPOSED = "Proposed"
    COUNTERED = "Countered"
    CONFIRMED = "Confirmed"
    WITHDRAWN = "Withdrawn"
    CANCELLED = "Cancelled"
    UNRESOLVED = "Unresolved"


class MeetingStatus(enum.StrEnum):
    CONFIRMED = "Confirmed"
    CANCELLED = "Cancelled"
    COMPLETED = "Completed"


class MeetingFormat(enum.StrEnum):
    VIDEO = "video"
    PHONE = "phone"
    IN_PERSON = "in_person"


class SlotOrigin(enum.StrEnum):
    """Whether a Slot belongs to the admin's proposal or the candidate's counter."""

    PROPOSAL = "proposal"
    COUNTER = "counter"


class OutcomeDecision(enum.StrEnum):
    APPROVE = "approve"
    DECLINE = "decline"


class ReminderParty(enum.StrEnum):
    CANDIDATE = "candidate"
    ADMIN = "admin"


class ReminderStatus(enum.StrEnum):
    PENDING = "Pending"
    DISPATCHING = "Dispatching"
    SENT = "Sent"
    FAILED = "Failed"
    CANCELLED = "Cancelled"
    SKIPPED = "Skipped"
