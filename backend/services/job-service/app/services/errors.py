"""Domain errors raised by the service layer.

The API layer maps each to one HTTP status and the error envelope
(app/api/errors.py); services never import FastAPI. Messages are fixed strings
that never carry an internal address or a peer response body.
"""

from collections.abc import Sequence


class ServiceError(Exception):
    code = "error"
    message = "The request could not be completed."

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.message)
        self.message = message or self.message


class ValidationFailed(ServiceError):
    """422: one or more submitted fields are invalid; ``fields`` lists every one."""

    code = "validation_error"
    message = "A submitted field is invalid."

    def __init__(self, fields: Sequence[str], message: str | None = None) -> None:
        super().__init__(message)
        self.fields = list(fields)


class AuthenticationRequired(ServiceError):
    """401: no valid session (missing/invalid/expired token, Disabled account, bad key)."""

    code = "unauthenticated"
    message = "Authentication is required."


class Forbidden(ServiceError):
    """403: authenticated but not permitted."""

    code = "forbidden"
    message = "You are not allowed to perform this action."


class ReferrerNotApproved(Forbidden):
    code = "referrer_not_approved"
    message = "Your referrer profile is not approved, so you cannot manage referral jobs."


class ThreadReferrerNotApproved(ReferrerNotApproved):
    """403 with the same code: a non-approved Referrer cannot start or post (threads 6.9, 7.6)."""

    message = "Your referrer profile is not approved, so you cannot send messages yet."


class BrowsingNotAvailable(Forbidden):
    code = "browsing_not_available"
    message = "Job browsing is not available for your account yet."


class NotFound(ServiceError):
    """404: identical for a missing job and one outside the caller's scope (11.5)."""

    code = "not_found"
    message = "Not found."


class StatusConflict(ServiceError):
    """409 carrying the job's current status."""

    def __init__(self, current_status: str, message: str | None = None) -> None:
        super().__init__(message)
        self.current_status = current_status


class TransitionNotPermitted(StatusConflict):
    code = "transition_not_permitted"
    message = "This status change is not permitted from the job's current status."


class JobClosed(StatusConflict):
    code = "job_closed"
    message = "A closed job cannot be edited."


class ThreadWriteFailed(ServiceError):
    """503: a thread, Message or Thread_Event could not be persisted; nothing changed (13.4)."""

    code = "temporary_failure"
    message = "The message could not be saved. Try again shortly."


class OperationNotSupported(ServiceError):
    """405: Messages, Thread_Events and Thread anchors cannot be changed (threads 11.6)."""

    code = "operation_not_supported"
    message = "This operation is not supported."


class DependencyUnavailable(ServiceError):
    """503: a required peer contract timed out, was unreachable or answered unexpectedly."""

    code = "dependency_unavailable"
    message = "A required service is temporarily unavailable. Try again shortly."


class TooManyRequests(ServiceError):
    """429: the public job routes' per-address limit was reached (public-job-board 4.5)."""

    code = "too_many_requests"
    message = "Too many requests. Try again in a minute."

    def __init__(self, retry_after_seconds: int, message: str | None = None) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class JobNotOpen(NotFound):
    """404 on the public job page: paused, closed, expired or unknown (public-job-board 2.4)."""

    code = "job_not_open"
    message = "This job is no longer open."


class CountsUnavailable(DependencyUnavailable):
    """503: interested counts cannot be read, so the no-interest rule cannot answer
    (admin-dashboard-and-analytics 7.6)."""

    code = "counts_unavailable"
    message = "Application counts are unavailable right now."


class TooManyJobs(ServiceError):
    """413: the Jobs view is limited to MAX_OVERVIEW_JOBS jobs (admin-dashboard design)."""

    code = "too_many_jobs"
    message = "There are too many jobs to show at once."


# --- external-job-feed ----------------------------------------------------------------


class SourceConflict(ServiceError):
    """409: a Source with the same Provider and source identifier exists (1.8)."""

    code = "conflict"
    message = "A source with this provider and identifier already exists."


class SourceApprovalRequired(SourceConflict):
    """409: the Source's configuration changed since its last approval (1.3)."""

    message = "This source needs a new approval before it can be enabled."


class IngestionInProgress(StatusConflict):
    """409 naming the active Ingestion_Run in ``current_status`` (5.3, 6.5)."""

    code = "ingestion_in_progress"
    message = "An ingestion run is already in progress."


class ReviewItemConflict(StatusConflict):
    """409 carrying the Review_Item's current Review_Status (16.9)."""

    code = "conflict"
    message = "This item has already been decided."


class ReviewItemExpired(ReviewItemConflict):
    """409: the item's job is no longer listed by its source, so it cannot be approved (14.4)."""

    code = "review_item_expired"
    message = "This job has expired in its source and can no longer be approved."


class DuplicateConfirmationRequired(ReviewItemConflict):
    """409: the item has a Duplicate_Flag and the approval did not confirm it (12.6)."""

    code = "duplicate_flag_confirmation_required"
    message = "This item may duplicate another job. Confirm the approval to continue."
