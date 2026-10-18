"""Domain errors raised by the service layer.

The API layer maps each to one HTTP status and the shared error envelope
(app/api/errors.py); services never import FastAPI.
"""


class ServiceError(Exception):
    code = "error"
    message = "The request could not be completed."

    def __init__(self, message: str | None = None, *, field: str | None = None) -> None:
        super().__init__(message or self.message)
        self.message = message or self.message
        self.field = field


class ValidationFailed(ServiceError):
    """422: a submitted field is invalid."""

    code = "validation_error"
    message = "A submitted field is invalid."


class AuthenticationRequired(ServiceError):
    """401: no valid session (missing/invalid/expired token, unknown or disabled account)."""

    code = "unauthenticated"
    message = "Authentication is required."


class InvalidCredentials(AuthenticationRequired):
    """401: uniform login failure; never reveals whether the email is registered."""

    code = "invalid_credentials"
    message = "Invalid email or password."


class AccountDisabled(AuthenticationRequired):
    code = "account_disabled"
    message = "This account is disabled."


class InvalidRefreshToken(AuthenticationRequired):
    code = "invalid_refresh_token"
    message = "The session can no longer be refreshed. Sign in again."


class Forbidden(ServiceError):
    """403: authenticated but not permitted."""

    code = "forbidden"
    message = "You are not allowed to perform this action."


class VerificationRequired(Forbidden):
    code = "verification_required"
    message = "Verify your email address before signing in."


class Conflict(ServiceError):
    """409: the resource already exists."""

    code = "conflict"
    message = "An account with this email already exists."


class InvalidToken(ServiceError):
    """400: a verification or reset token is unknown, consumed, superseded or expired."""

    code = "invalid_token"
    message = "This link is invalid or has expired."


class NotFound(ServiceError):
    code = "not_found"
    message = "Not found."
