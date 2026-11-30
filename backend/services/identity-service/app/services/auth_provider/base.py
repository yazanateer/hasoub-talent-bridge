from dataclasses import dataclass
from typing import Protocol

from app.models.enums import Role


class InvalidTokenError(Exception):
    """An access token is malformed, mis-signed, from another issuer or expired."""


class AuthProviderError(Exception):
    """The provider could not answer: an outage, throttling, or a password its policy refuses.

    Never raised for a wrong password, which is a ``False`` from ``check_password``.
    The message carries the operation and the provider's error code only, never a
    password or an email.
    """

    def __init__(self, operation: str, code: str) -> None:
        super().__init__(f"{operation}: {code}")
        self.operation = operation
        self.code = code


class TokenClaims(Protocol):
    @property
    def sub(self) -> str:  # Account id
        ...

    @property
    def role(self) -> Role: ...

    @property
    def iss(self) -> str: ...

    @property
    def iat(self) -> int: ...

    @property
    def exp(self) -> int: ...


@dataclass(frozen=True)
class AccessTokenClaims:
    sub: str
    role: Role
    iss: str
    iat: int
    exp: int


class AuthProvider(Protocol):
    """The single seam for credential and access-token mechanics.

    No business or authorization logic lives behind this interface; callers in
    app/api and app/services depend only on these methods, so swapping the
    implementation is a configuration change (AUTH_PROVIDER).
    """

    name: str

    # Credentials (infra-baseline 2.7). Each write returns the value identity
    # stores in Account.hashed_password: the local provider's bcrypt hash, a
    # managed provider's marker, or UNUSABLE_PASSWORD when there is no password.

    async def create_user(
        self, *, account_id: str, email: str, password: str | None, role: Role
    ) -> str:
        """Create the credential of a new Account; ``None`` for no usable password."""
        ...

    async def check_password(
        self, *, account_id: str, email: str, password: str, stored: str | None
    ) -> bool:
        """Whether ``password`` is the Account's; ``stored`` None or unusable is False.

        Takes as long for an unknown or password-less Account as for a wrong
        password, so the timing tells nothing apart.
        """
        ...

    async def set_password(self, *, account_id: str, email: str, password: str | None) -> str:
        """Replace the credential; ``None`` leaves no usable password."""
        ...

    async def delete_user(self, *, account_id: str) -> None:
        """Remove the credential with the Account; nothing to do when it lives in identity."""
        ...

    def issue_access_token(self, *, account_id: str, role: Role) -> str: ...

    def verify_access_token(self, token: str) -> TokenClaims:
        """Return the verified claims or raise InvalidTokenError."""
        ...

    def role_to_group(self, role: Role) -> str: ...

    def group_to_role(self, group: str) -> Role: ...
