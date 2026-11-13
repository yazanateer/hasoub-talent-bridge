"""Domain errors raised by the matching service layer (matching-and-scoring).

The API layer maps each to one HTTP status and the shared error envelope
``{"error": {"code", "message", "field?", "detail?"}}``; services never import
FastAPI. Messages are fixed strings that never embed an internal address.
"""

from typing import Any


class ServiceError(Exception):
    code = "error"
    message = "The request could not be completed."

    def __init__(self, message: str | None = None, *, field: str | None = None) -> None:
        super().__init__(message or self.message)
        self.message = message or self.message
        self.field = field

    @property
    def detail(self) -> dict[str, Any] | None:
        """Extra machine-readable context for the envelope; none by default."""
        return None


class AuthenticationRequired(ServiceError):
    """401: no authenticated session, or no valid internal service key."""

    code = "unauthenticated"
    message = "Authentication is required."


class Forbidden(ServiceError):
    """403: authenticated but not permitted."""

    code = "forbidden"
    message = "You are not allowed to perform this action."


class NotFound(ServiceError):
    """404: the resource does not exist or is not visible to the caller."""

    code = "not_found"
    message = "The requested resource was not found."


class DependencyUnavailable(ServiceError):
    """503: a service this request depends on did not answer."""

    code = "dependency_unavailable"
    message = "A required service is temporarily unavailable. Try again shortly."


class BelowThresholdConfirmation(ServiceError):
    """409: recommending a Candidate whose Band is below Recommended needs a confirmation.

    The soft confirmation of Requirement 4.4: nothing is recorded, and the response
    carries the score and band so the HL_Admin can confirm knowingly. Repeating the
    action with the confirmation set completes it and writes the Override_Log.
    """

    code = "below_threshold_confirmation_required"
    message = "This candidate is below the Recommended band for this job. Confirm to continue."

    def __init__(self, *, score: int, band: str) -> None:
        super().__init__()
        self.score = score
        self.band = band

    @property
    def detail(self) -> dict[str, Any]:
        return {"score": self.score, "band": self.band}
