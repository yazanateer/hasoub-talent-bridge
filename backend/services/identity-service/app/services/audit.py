import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock, utcnow
from app.models.audit_log import AuditLog

ACCOUNT_CREATED = "account.created"
ACCOUNT_VERIFIED = "account.verified"
ROLE_CHANGED = "role.changed"
STATE_CHANGED = "state.changed"
LOGIN_FAILED = "login.failed"
PASSWORD_RESET = "password.reset"
# google-sign-in: payloads carry the method and states only, never an email,
# a Google account id or a token.
GOOGLE_LINKED = "google.linked"
GOOGLE_UNLINKED = "google.unlinked"
PASSWORD_INVALIDATED = "password.invalidated"
# referrers-and-jobs: payloads carry state and field names only, never profile
# values or the decline message.
REFERRER_PROFILE_CREATED = "referrer.profile_created"
REFERRER_PROFILE_UPDATED = "referrer.profile_updated"
REFERRER_APPROVAL_CHANGED = "referrer.approval_changed"

# Keys that must never reach an audit entry.
_FORBIDDEN_KEYS = frozenset({"password", "new_password", "hashed_password", "token"})


class AuditService:
    """Append-only audit writes. There is deliberately no update or delete method."""

    def __init__(self, db: AsyncSession, clock: Clock = utcnow) -> None:
        self._db = db
        self._clock = clock

    async def record(
        self,
        *,
        action: str,
        actor_account_id: uuid.UUID | None,
        target_account_id: uuid.UUID | None,
        before: dict[str, Any] | None = None,
        after: dict[str, Any] | None = None,
    ) -> AuditLog:
        for payload in (before, after):
            if payload and _FORBIDDEN_KEYS & payload.keys():
                raise ValueError("audit entries must not carry credentials or tokens")
        entry = AuditLog(
            id=uuid.uuid4(),
            action=action,
            actor_account_id=actor_account_id,
            target_account_id=target_account_id,
            before=before,
            after=after,
            created_at=self._clock(),
        )
        self._db.add(entry)
        await self._db.flush()
        return entry
