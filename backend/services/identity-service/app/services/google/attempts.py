"""The Google_Attempt store: one sign-in with Google, from start to callback (google-sign-in 6).

``start`` opens an attempt and hands back, once, the values only the browser and
Google may hold: ``state`` (travels through Google), the ``binding`` (the
HttpOnly cookie), the ``nonce`` and the PKCE challenge. Only hashes of ``state``
and ``binding`` are stored; the nonce and the PKCE verifier stay until the
attempt ends, because the server needs them to check Google's answer.

``claim`` accepts the callback only for an attempt that this browser started
(6.1), at most once (6.2), and before it expires (6.3). It marks the attempt used
in the same transaction, under a row lock, so two concurrent callbacks cannot
both pass. ``finish`` clears the nonce and the verifier whatever the outcome.

When Google proved an email that belongs to no Account and the person still has
to choose a Role, ``issue_ticket`` keeps the identity on the attempt behind a
one-time ticket; ``redeem_ticket`` hands it back once, before the attempt
expires, and clears it.

Every refusal is ``GoogleSignInFailed`` with a reason for the Audit_Log only.
Methods flush but never commit; the calling service owns the transaction.
"""

import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock, utcnow
from app.core.config import Settings
from app.models.enums import Role
from app.models.google_attempt import GoogleAttempt
from app.services.auth_provider.google import GoogleIdentity, code_challenge
from app.services.errors import GoogleSignInFailed
from app.services.tokens import hash_token

Intent = Literal["sign_in", "sign_up", "link"]
SIGN_UP_ROLES = frozenset({Role.CANDIDATE, Role.REFERRER})
# Attempts are kept this long after they start, then deleted by the next start.
RETENTION = timedelta(hours=1)


@dataclass(frozen=True)
class StartedAttempt:
    """What ``start`` returns once; none of the secrets here is stored in plain form."""

    attempt_id: uuid.UUID
    state: str
    binding: str
    nonce: str
    code_challenge: str
    expires_at: datetime


@dataclass(frozen=True)
class PendingSignUp:
    """A Google identity waiting for its Role choice, handed back once by a ticket."""

    attempt_id: uuid.UUID
    identity: GoogleIdentity
    return_to: str | None


def _secret(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


class GoogleAttemptStore:
    def __init__(self, db: AsyncSession, settings: Settings, clock: Clock = utcnow) -> None:
        self._db = db
        self._settings = settings
        self._clock = clock

    async def start(
        self,
        *,
        intent: Intent,
        role: Role | None = None,
        return_to: str | None = None,
        account_id: uuid.UUID | None = None,
    ) -> StartedAttempt:
        """Open an attempt. The caller has already checked the Role and the session."""
        if intent == "sign_up" and role not in SIGN_UP_ROLES:
            raise ValueError("a sign-up attempt needs the Role Candidate or Referrer")
        if intent != "sign_up" and role is not None:
            raise ValueError("only a sign-up attempt carries a Role")
        if (intent == "link") != (account_id is not None):
            raise ValueError("a link attempt, and only a link attempt, names its Account")
        now = self._clock()
        await self._db.execute(
            delete(GoogleAttempt).where(GoogleAttempt.created_at < now - RETENTION)
        )
        state, binding, nonce = _secret(), _secret(), _secret(24)
        verifier = _secret(48)  # 64 characters, within PKCE's 43 to 128
        expires_at = now + timedelta(seconds=self._settings.google_attempt_ttl_seconds)
        attempt = GoogleAttempt(
            id=uuid.uuid4(),
            state_hash=hash_token(state),
            binding_hash=hash_token(binding),
            nonce=nonce,
            code_verifier=verifier,
            intent=intent,
            role=role,
            account_id=account_id,
            return_to=return_to,
            created_at=now,
            expires_at=expires_at,
        )
        self._db.add(attempt)
        await self._db.flush()
        return StartedAttempt(
            attempt_id=attempt.id,
            state=state,
            binding=binding,
            nonce=nonce,
            code_challenge=code_challenge(verifier),
            expires_at=expires_at,
        )

    async def claim(self, *, state: str, binding: str | None) -> GoogleAttempt:
        """The attempt this callback belongs to, marked used; refused otherwise."""
        now = self._clock()
        attempt = await self._db.scalar(
            select(GoogleAttempt)
            .where(GoogleAttempt.state_hash == hash_token(state))
            .with_for_update()
        )
        if attempt is None:
            raise GoogleSignInFailed("unknown_attempt")
        if not binding or not hmac.compare_digest(attempt.binding_hash, hash_token(binding)):
            raise GoogleSignInFailed("other_browser")
        if attempt.used_at is not None:
            raise GoogleSignInFailed("replayed")
        if attempt.expires_at <= now:
            raise GoogleSignInFailed("expired")
        if attempt.nonce is None or attempt.code_verifier is None:
            raise GoogleSignInFailed("finished")
        attempt.used_at = now
        await self._db.flush()
        return attempt

    async def finish(self, attempt: GoogleAttempt) -> None:
        """Forget the nonce and the PKCE verifier; called whatever Google answered."""
        attempt.nonce = None
        attempt.code_verifier = None
        await self._db.flush()

    async def issue_ticket(self, attempt: GoogleAttempt, identity: GoogleIdentity) -> str:
        """Keep a verified identity until its Role is chosen; the ticket is returned once."""
        if not identity.email_verified:
            raise ValueError("a ticket is issued only for an email Google verified")
        ticket = _secret()
        attempt.ticket_hash = hash_token(ticket)
        attempt.pending_subject = identity.subject
        attempt.pending_email = identity.email
        attempt.pending_name = identity.name
        await self._db.flush()
        return ticket

    async def redeem_ticket(self, ticket: str) -> PendingSignUp:
        """The identity behind a ticket, once and before the attempt expires."""
        now = self._clock()
        attempt = await self._db.scalar(
            select(GoogleAttempt)
            .where(GoogleAttempt.ticket_hash == hash_token(ticket))
            .with_for_update()
        )
        if attempt is None:
            raise GoogleSignInFailed("unknown_ticket")
        if attempt.expires_at <= now:
            raise GoogleSignInFailed("expired")
        if attempt.pending_subject is None or attempt.pending_email is None:
            raise GoogleSignInFailed("ticket_used")
        pending = PendingSignUp(
            attempt_id=attempt.id,
            identity=GoogleIdentity(
                subject=attempt.pending_subject,
                email=attempt.pending_email,
                email_verified=True,  # a ticket is issued only for a verified email
                name=attempt.pending_name,
            ),
            return_to=attempt.return_to,
        )
        attempt.ticket_hash = None
        attempt.pending_subject = None
        attempt.pending_email = None
        attempt.pending_name = None
        await self._db.flush()
        return pending
