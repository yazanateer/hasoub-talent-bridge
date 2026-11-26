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


class ProfileAlreadyExists(Conflict):
    """409: the account already has a Referrer_Profile (referrers-and-jobs 1.5)."""

    code = "profile_exists"
    message = "A referrer profile already exists for this account."


class StateConflict(Conflict):
    """409 carrying the current state, so the caller can show why it was rejected."""

    def __init__(self, current_state: str, message: str | None = None) -> None:
        super().__init__(message)
        self.current_state = current_state


class ProfileNotEditable(StateConflict):
    """409: a Referrer_Profile is editable only while Pending_Approval (2.4)."""

    code = "profile_not_editable"
    message = "The referrer profile cannot be edited in its current approval state."


class ApprovalTransitionNotPermitted(StateConflict):
    """409: the approval transition is not in the table (3.3, 3.4)."""

    code = "approval_transition_not_permitted"
    message = "This approval decision is not permitted in the current approval state."


class GoogleSignInFailed(ServiceError):
    """400: a sign-in with Google is refused (google-sign-in 6, 7.3).

    One code for every reason, so the answer never tells which check failed or
    whether an Account exists (7.5). ``reason`` is for the Audit_Log only.
    """

    code = "google_sign_in_failed"
    message = "Signing in with Google did not work. Please try again."

    def __init__(self, reason: str) -> None:
        super().__init__()
        self.reason = reason


class GoogleLinkRequired(Conflict):
    """409: automatic linking is off and an Account already uses this email (Open Question 1).

    The person signs in with their password and links Google from their account page.
    """

    code = "link_required"
    message = (
        "An account with this email already exists. Sign in with your password, "
        "then add Google from your account page."
    )


class PasswordRequired(Conflict):
    """409: removing the Google link would leave the Account with no way to sign in (4.5)."""

    code = "password_required"
    message = "Set a password before you remove Google sign-in."


class GoogleSignInDisabled(NotFound):
    """404: Google_Sign_In is switched off (google-sign-in 1.3, 9.1)."""

    code = "google_disabled"
    message = "Signing in with Google is not available."
