from dataclasses import dataclass
from typing import Protocol

from app.models.enums import Role


class InvalidTokenError(Exception):
    """An access token is malformed, mis-signed, from another issuer or expired."""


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

    def hash_password(self, plaintext: str) -> str: ...

    def verify_password(self, plaintext: str, hashed: str) -> bool: ...

    def issue_access_token(self, *, account_id: str, role: Role) -> str: ...

    def verify_access_token(self, token: str) -> TokenClaims:
        """Return the verified claims or raise InvalidTokenError."""
        ...

    def role_to_group(self, role: Role) -> str: ...

    def group_to_role(self, group: str) -> Role: ...
