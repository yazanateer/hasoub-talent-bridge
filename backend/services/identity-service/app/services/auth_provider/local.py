import uuid
from collections.abc import Callable, Mapping
from datetime import UTC, datetime

import jwt
from passlib.context import CryptContext

from app.models.account import UNUSABLE_PASSWORD
from app.models.enums import ROLE_GROUP_MAP, Role
from app.services.auth_provider.base import AccessTokenClaims, InvalidTokenError

_ALGORITHM = "HS256"
_REQUIRED_CLAIMS = ["sub", "role", "iss", "iat", "exp"]


def _utcnow() -> datetime:
    return datetime.now(UTC)


class LocalAuthProvider:
    """In-process provider: bcrypt passwords and HS256 JWT access tokens.

    Opens no network connection. ``bcrypt_sha256`` pre-hashes with SHA-256 so
    passwords longer than bcrypt's 72-byte input limit are not truncated.
    """

    name = "local"

    def __init__(
        self,
        *,
        jwt_secret: str,
        issuer: str,
        access_token_ttl_seconds: int,
        role_group_map: Mapping[Role, str] = ROLE_GROUP_MAP,
        clock: Callable[[], datetime] = _utcnow,
        bcrypt_rounds: int | None = None,
    ) -> None:
        self._secret = jwt_secret
        self._issuer = issuer
        self._ttl = access_token_ttl_seconds
        self._role_to_group = dict(role_group_map)
        self._group_to_role = {group: role for role, group in role_group_map.items()}
        if len(self._group_to_role) != len(Role) or set(self._role_to_group) != set(Role):
            raise ValueError("role_group_map must map each Role to a distinct group")
        self._clock = clock
        # bcrypt_rounds is lowered only by tests; production uses passlib's default.
        rounds = {"bcrypt_sha256__rounds": bcrypt_rounds} if bcrypt_rounds else {}
        self._crypt = CryptContext(schemes=["bcrypt_sha256"], **rounds)
        # Verified against when there is no usable hash, so every check costs the same.
        self._dummy_hash: str | None = None

    def hash_password(self, plaintext: str) -> str:
        hashed: str = self._crypt.hash(plaintext)
        return hashed

    def verify_password(self, plaintext: str, hashed: str) -> bool:
        try:
            return bool(self._crypt.verify(plaintext, hashed))
        except (ValueError, TypeError):
            return False

    def _dummy(self) -> str:
        if self._dummy_hash is None:
            self._dummy_hash = self.hash_password(uuid.uuid4().hex)
        return self._dummy_hash

    async def create_user(
        self, *, account_id: str, email: str, password: str | None, role: Role
    ) -> str:
        return UNUSABLE_PASSWORD if password is None else self.hash_password(password)

    async def check_password(
        self, *, account_id: str, email: str, password: str, stored: str | None
    ) -> bool:
        if stored is None or stored == UNUSABLE_PASSWORD:
            # Spend the same hash work, so neither the answer nor its timing tells
            # an unknown or password-less Account from a wrong password.
            self.verify_password(password, self._dummy())
            return False
        return self.verify_password(password, stored)

    async def set_password(self, *, account_id: str, email: str, password: str | None) -> str:
        return UNUSABLE_PASSWORD if password is None else self.hash_password(password)

    async def delete_user(self, *, account_id: str) -> None:
        # The credential is the Account row's own column; nothing else holds it.
        return None

    def issue_access_token(self, *, account_id: str, role: Role) -> str:
        iat = int(self._clock().timestamp())
        payload = {
            "sub": account_id,
            "role": Role(role).value,
            "iss": self._issuer,
            "iat": iat,
            "exp": iat + self._ttl,
        }
        return jwt.encode(payload, self._secret, algorithm=_ALGORITHM)

    def verify_access_token(self, token: str) -> AccessTokenClaims:
        try:
            # Expiry is checked below against the injected clock, not PyJWT's.
            payload = jwt.decode(
                token,
                self._secret,
                algorithms=[_ALGORITHM],
                issuer=self._issuer,
                options={"require": _REQUIRED_CLAIMS, "verify_exp": False},
            )
            claims = AccessTokenClaims(
                sub=str(payload["sub"]),
                role=Role(payload["role"]),
                iss=str(payload["iss"]),
                iat=int(payload["iat"]),
                exp=int(payload["exp"]),
            )
        except (jwt.PyJWTError, ValueError, TypeError) as exc:
            raise InvalidTokenError(str(exc)) from exc
        if claims.exp <= int(self._clock().timestamp()):
            raise InvalidTokenError("access token expired")
        return claims

    def role_to_group(self, role: Role) -> str:
        return self._role_to_group[Role(role)]

    def group_to_role(self, group: str) -> Role:
        try:
            return self._group_to_role[group]
        except KeyError as exc:
            raise ValueError(f"unknown auth-provider group: {group!r}") from exc
