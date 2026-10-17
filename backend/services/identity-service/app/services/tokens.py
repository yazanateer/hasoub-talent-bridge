import hashlib
import secrets
import uuid
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock, utcnow
from app.core.config import Settings
from app.models.account import Account
from app.models.refresh_token import RefreshToken
from app.models.reset_token import ResetToken
from app.models.verification_token import VerificationToken
from app.services.errors import InvalidRefreshToken, InvalidToken


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _new_token() -> str:
    return secrets.token_urlsafe(32)


class TokenService:
    """Lifecycle of the opaque server-side tokens: refresh, verification, reset.

    Tokens are random, returned once to the caller, and stored only as SHA-256
    hashes. Methods flush but never commit; the calling service owns the
    transaction.
    """

    def __init__(self, db: AsyncSession, settings: Settings, clock: Clock = utcnow) -> None:
        self._db = db
        self._settings = settings
        self._clock = clock

    def _expiry(self, ttl_seconds: int) -> datetime:
        return self._clock() + timedelta(seconds=ttl_seconds)

    # Refresh tokens -------------------------------------------------------

    async def issue_refresh_token(self, account_id: uuid.UUID) -> str | None:
        if not self._settings.auth_refresh_token_enabled:
            return None
        token = _new_token()
        self._db.add(
            RefreshToken(
                id=uuid.uuid4(),
                account_id=account_id,
                token_hash=hash_token(token),
                expires_at=self._expiry(self._settings.auth_refresh_token_ttl_seconds),
                created_at=self._clock(),
            )
        )
        await self._db.flush()
        return token

    async def rotate_refresh_token(self, presented: str) -> tuple[str, Account]:
        """Revoke the presented refresh token and issue its replacement."""
        if not self._settings.auth_refresh_token_enabled:
            raise InvalidRefreshToken()
        now = self._clock()
        row = await self._db.scalar(
            select(RefreshToken)
            .where(RefreshToken.token_hash == hash_token(presented))
            .with_for_update()
        )
        if row is None or row.revoked_at is not None or row.expires_at <= now:
            raise InvalidRefreshToken()
        account = await self._db.get(Account, row.account_id)
        if account is None:
            raise InvalidRefreshToken()
        row.revoked_at = now
        replacement = await self.issue_refresh_token(account.id)
        assert replacement is not None
        return replacement, account

    async def revoke_refresh_token(self, presented: str) -> None:
        await self._db.execute(
            update(RefreshToken)
            .where(RefreshToken.token_hash == hash_token(presented))
            .where(RefreshToken.revoked_at.is_(None))
            .values(revoked_at=self._clock())
        )

    async def revoke_refresh_tokens(self, account_id: uuid.UUID) -> None:
        await self._db.execute(
            update(RefreshToken)
            .where(RefreshToken.account_id == account_id)
            .where(RefreshToken.revoked_at.is_(None))
            .values(revoked_at=self._clock())
        )

    # Verification tokens --------------------------------------------------

    async def issue_verification_token(self, account_id: uuid.UUID) -> str:
        now = self._clock()
        # A resend supersedes every earlier unconsumed token for the account.
        await self._db.execute(
            update(VerificationToken)
            .where(VerificationToken.account_id == account_id)
            .where(VerificationToken.consumed_at.is_(None))
            .values(consumed_at=now)
        )
        token = _new_token()
        self._db.add(
            VerificationToken(
                id=uuid.uuid4(),
                account_id=account_id,
                token_hash=hash_token(token),
                expires_at=self._expiry(self._settings.auth_verification_token_ttl_seconds),
                created_at=now,
            )
        )
        await self._db.flush()
        return token

    async def consume_verification_token(self, presented: str) -> Account:
        now = self._clock()
        row = await self._db.scalar(
            select(VerificationToken)
            .where(VerificationToken.token_hash == hash_token(presented))
            .with_for_update()
        )
        if row is None or row.consumed_at is not None or row.expires_at <= now:
            raise InvalidToken()
        account = await self._db.get(Account, row.account_id)
        if account is None:
            raise InvalidToken()
        row.consumed_at = now
        await self._db.flush()
        return account

    # Reset tokens ---------------------------------------------------------

    async def issue_reset_token(self, account_id: uuid.UUID) -> str:
        now = self._clock()
        await self._db.execute(
            update(ResetToken)
            .where(ResetToken.account_id == account_id)
            .where(ResetToken.consumed_at.is_(None))
            .values(consumed_at=now)
        )
        token = _new_token()
        self._db.add(
            ResetToken(
                id=uuid.uuid4(),
                account_id=account_id,
                token_hash=hash_token(token),
                expires_at=self._expiry(self._settings.auth_reset_token_ttl_seconds),
                created_at=now,
            )
        )
        await self._db.flush()
        return token

    async def peek_reset_token(self, presented: str) -> ResetToken:
        """Return the usable reset token row without consuming it, or raise InvalidToken."""
        row = await self._db.scalar(
            select(ResetToken)
            .where(ResetToken.token_hash == hash_token(presented))
            .with_for_update()
        )
        if row is None or row.consumed_at is not None or row.expires_at <= self._clock():
            raise InvalidToken()
        return row

    async def consume_reset_token(self, presented: str) -> Account:
        row = await self.peek_reset_token(presented)
        account = await self._db.get(Account, row.account_id)
        if account is None:
            raise InvalidToken()
        row.consumed_at = self._clock()
        await self._db.flush()
        return account
