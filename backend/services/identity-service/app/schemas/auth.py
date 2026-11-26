import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field

from app.models.enums import AccountState, Role

EMAIL_MAX_LENGTH = 254


def _check_email_length(value: str) -> str:
    if len(value) > EMAIL_MAX_LENGTH:
        raise ValueError(f"email must be at most {EMAIL_MAX_LENGTH} characters")
    return value


# Syntactically valid email of at most 254 characters (registration, admin create).
Email = Annotated[EmailStr, AfterValidator(_check_email_length)]
# Any string up to 254 characters; used where a syntax error must not respond
# differently from an unknown email (login, resend, reset request).
EmailLookup = Annotated[str, Field(min_length=1, max_length=EMAIL_MAX_LENGTH)]
# The password policy (AUTH_PASSWORD_MIN_LENGTH) is enforced in the service layer
# so registration, admin creation and reset share one rule.
Password = str


class RegisterRequest(BaseModel):
    email: Email
    password: Password
    role: Role


class VerifyEmailRequest(BaseModel):
    token: str


class EmailRequest(BaseModel):
    email: EmailLookup


class LoginRequest(BaseModel):
    email: EmailLookup
    password: Password


class RefreshRequest(BaseModel):
    refresh_token: str


class PasswordResetConfirmRequest(BaseModel):
    token: str
    password: Password


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    refresh_token: str | None = None


class AcceptedResponse(BaseModel):
    """Uniform acknowledgement; identical whether or not the email is registered."""

    status: Literal["accepted"] = "accepted"


class AccountRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    role: Role
    account_state: AccountState
    preferred_locale: Literal["en", "ar", "he"] = "en"
    created_at: datetime
    # google-sign-in 4.3: which ways of signing in the Account has.
    has_password: bool = True
    google_linked: bool = False


class AccountContactRead(BaseModel):
    """Service-to-service contact lookup: exactly the fields needed to address email."""

    email: str
    preferred_locale: Literal["en", "ar", "he"] = "en"


class AdminCreateAccountRequest(BaseModel):
    email: Email
    password: Password
    role: Role


class ChangeRoleRequest(BaseModel):
    role: Role


class SetAccountStateRequest(BaseModel):
    account_state: AccountState
