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
