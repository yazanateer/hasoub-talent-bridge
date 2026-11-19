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
    # Admin note events (candidate-file-and-admin-notes); ``detail`` carries the
    # note id and tier, never the body. Admin-only on the timeline.
    NOTE_CREATED = "note_created"
    NOTE_EDITED = "note_edited"
    NOTE_DELETED = "note_deleted"
    # Deletion_Request status changes (candidate-file-and-admin-notes).
    DELETION_REQUESTED = "deletion_requested"
    DELETION_CANCELLED = "deletion_cancelled"
    DELETION_ERASING = "deletion_erasing"
    DELETION_COMPLETED = "deletion_completed"
    DELETION_COMPLETED_PENDING_DOWNSTREAM = "deletion_completed_pending_downstream"
    # Matching events (matching-and-scoring); written by ai-matching-service through
    # the internal matching contract when an HL_Admin recommends a candidate whose
    # band for a job is below Recommended (PRD A7).
    MATCH_OVERRIDE_RECOMMENDED = "match_override_recommended"
    # Candidate_Thread activity (threads Requirement 12). ``detail`` carries only the
    # Thread id and the Author_Label, never a body or subject.
    THREAD_STARTED = "Thread_Started"
    THREAD_MESSAGE_POSTED = "Thread_Message_Posted"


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


class NoteTier(enum.StrEnum):
    """The tier of an Admin_Note: which of the two note tables holds it."""

    AI_USABLE = "AI_Usable"
    HUMAN_ONLY = "Human_Only"


class ViewType(enum.StrEnum):
    """What an HL_Admin was shown, per File_View_Audit_Log entry."""

    FILE = "file"
    TIMELINE = "timeline"
    NOTES = "notes"
    CV = "cv"
    CV_ORIGINAL_FILE = "cv_original_file"
    # threads: an HL_Admin read of one or more Candidate_Thread Messages (5.3).
    THREADS = "threads"


class DeletionStatus(enum.StrEnum):
    REQUESTED = "Requested"
    ERASING = "Erasing"
    COMPLETED = "Completed"
    COMPLETED_PENDING_DOWNSTREAM = "Completed_Pending_Downstream"
    CANCELLED = "Cancelled"
