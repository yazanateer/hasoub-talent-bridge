"""Domain errors raised by the service layer.

The API layer maps each to one HTTP status and the error envelope
(app/api/errors.py); services never import FastAPI. Messages are fixed strings
that never carry an internal address, a key or a peer response body (13.14).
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


class ApplyNotAvailable(Forbidden):
    """403: the Candidate is not Approved_Active, or has no candidate record (1.7)."""

    code = "apply_not_available"
    message = "Applying to jobs is not available for your account yet."


class NotFound(ServiceError):
    """404: identical for a missing row and one outside the caller's scope (4.3, 6.6)."""

    code = "not_found"
    message = "Not found."


class Conflict(ServiceError):
    """409 base."""


class JobNotOpen(Conflict):
    """409: the Job does not accept new applications (1.5)."""

    code = "job_not_open"
    message = "This job is not open for new applications."


class TransitionNotPermitted(Conflict):
    """409 carrying the Application's current status (3.6)."""

    code = "transition_not_permitted"
    message = "This status change is not permitted from the application's current status."

    def __init__(self, current_status: str, message: str | None = None) -> None:
        super().__init__(message)
        self.current_status = current_status


class DependencyUnavailable(ServiceError):
    """503: a required peer contract timed out, was unreachable or answered unexpectedly."""

    code = "dependency_unavailable"
    message = "A required service is temporarily unavailable. Try again shortly."
