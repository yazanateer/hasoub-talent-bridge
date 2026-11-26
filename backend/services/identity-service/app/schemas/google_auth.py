"""Request and response shapes of Google_Sign_In (google-sign-in, design "API")."""

from typing import Literal

from pydantic import BaseModel, Field

from app.models.enums import Role
from app.schemas.auth import TokenResponse


class AuthOptions(BaseModel):
    """Which sign-in methods the Frontend may offer (1.1 to 1.3)."""

    google: bool


class SignInMethods(BaseModel):
    """How the signed-in Account can sign in (4.3): email and password, Google, or both."""

    email: bool
    google: bool


class GoogleStartRequest(BaseModel):
    intent: Literal["sign_in", "sign_up", "link"]
    role: Role | None = None
    return_to: str | None = Field(default=None, max_length=2048)


class GoogleStartResponse(BaseModel):
    authorization_url: str


class GoogleCompleteRequest(BaseModel):
    code: str = Field(min_length=1, max_length=4096)
    state: str = Field(min_length=1, max_length=256)


class GoogleRoleRequest(BaseModel):
    ticket: str = Field(min_length=1, max_length=256)
    role: Role


class GoogleOutcome(BaseModel):
    """``session``: signed in; ``choose_role``: pick Candidate or Referrer with ``ticket``;
    ``linked``: Google was added to the signed-in Account."""

    outcome: Literal["session", "choose_role", "linked"]
    token: TokenResponse | None = None
    new_account: bool = False
    return_to: str | None = None
    ticket: str | None = None
    # Google's display name, to prefill a new Account's registration form (3.7).
    name: str | None = None
