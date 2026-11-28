"""Domain errors raised by the matching service layer (matching-and-scoring).

The API layer maps each to one HTTP status and the shared error envelope
``{"error": {"code", "message", "field?", "detail?"}}``; services never import
FastAPI. Messages are fixed strings that never embed an internal address.
"""

from datetime import datetime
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


class InvalidCourseUrl(ServiceError):
    """422: a Course_Link address that is not a usable https address (skill-gap-insights 5.3).

    ``detail.reason`` names the rule it broke, so the page can say why in any language.
    """

    code = "invalid_course_url"
    message = "The course address must be a full https address."

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message, field="url")
        self.reason = reason

    @property
    def detail(self) -> dict[str, Any]:
        return {"reason": self.reason}


class InvalidCourseTitle(ServiceError):
    """422: a Course_Link title that is empty or longer than allowed (skill-gap-insights 5.1)."""

    code = "validation_error"
    message = "The course title must be 1 to 120 characters."

    def __init__(self) -> None:
        super().__init__(field="title")


class UnknownSkill(ServiceError):
    """422: a skill neither in the vocabulary nor in any Open_Job (skill-gap-insights 5.1)."""

    code = "unknown_skill"
    message = "This skill is not known to the platform or to any open job."

    def __init__(self) -> None:
        super().__init__(field="skill")


class TooManyCourseLinks(ServiceError):
    """409: a skill already has the most Course_Links allowed (skill-gap-insights 5.1)."""

    code = "too_many_course_links"
    message = "This skill already has the most course links allowed."

    def __init__(self, *, limit: int) -> None:
        super().__init__()
        self.limit = limit

    @property
    def detail(self) -> dict[str, Any]:
        return {"limit": self.limit}


# --- ai-help-assistant ------------------------------------------------------------


class AssistantDisabled(ServiceError):
    """404: the Assistant is switched off (ASSISTANT_ENABLED=false) (5.5)."""

    code = "assistant_disabled"
    message = "The assistant is not available."


class QuestionEmptyError(ServiceError):
    """422: a Question with no text after trimming (5.4)."""

    code = "question_empty"
    message = "Write a question first."

    def __init__(self) -> None:
        super().__init__(field="question")


class QuestionTooLongError(ServiceError):
    """422: a Question longer than ASSISTANT_QUESTION_MAX_CHARS (5.4)."""

    code = "question_too_long"
    message = "The question is too long."

    def __init__(self, *, max_chars: int) -> None:
        super().__init__(field="question")
        self.max_chars = max_chars

    @property
    def detail(self) -> dict[str, Any]:
        return {"max_chars": self.max_chars}


class DailyLimitReachedError(ServiceError):
    """429: the account asked its daily number of Questions (5.3).

    ``detail.retry_after`` is the next local midnight, when the allowance renews.
    """

    code = "daily_limit_reached"
    message = "You have asked all your questions for today."

    def __init__(self, *, retry_after: datetime) -> None:
        super().__init__()
        self.retry_after = retry_after

    @property
    def detail(self) -> dict[str, Any]:
        return {"retry_after": self.retry_after.isoformat()}


class AssistantUnavailable(ServiceError):
    """503: the model failed or exceeded its timeout; the Question still counts (8.1)."""

    code = "assistant_unavailable"
    message = "The assistant cannot answer right now. Try again shortly."
