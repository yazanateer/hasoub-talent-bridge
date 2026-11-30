import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock, utcnow
from app.core.config import Settings
from app.models.account import Account
from app.models.enums import AccountState, Role
from app.services import audit
from app.services.audit import AuditService
from app.services.auth_provider import AuthProvider
from app.services.errors import (
    AccountDisabled,
    Conflict,
    Forbidden,
    InvalidCredentials,
    ValidationFailed,
    VerificationRequired,
)
from app.services.notifications import TokenNotifier
from app.services.passwords import check_password_policy, normalize_email
from app.services.tokens import TokenService

SELF_REGISTRATION_ROLES = frozenset({Role.CANDIDATE, Role.REFERRER})


@dataclass(frozen=True)
class IssuedSession:
    account: Account
    access_token: str
    refresh_token: str | None
    expires_in: int


def issue_session(
    provider: AuthProvider, settings: Settings, account: Account, refresh_token: str | None
) -> IssuedSession:
    """The Session every sign-in method returns: same token, Role and lifetime (2.2)."""
    return IssuedSession(
        account=account,
        access_token=provider.issue_access_token(account_id=str(account.id), role=account.role),
        refresh_token=refresh_token,
        expires_in=settings.auth_access_token_ttl_seconds,
    )


async def find_account_by_email(db: AsyncSession, email: str) -> Account | None:
    return await db.scalar(
        select(Account).where(Account.email_normalized == normalize_email(email))
    )


class AuthService:
    """Registration, verification, login, refresh, logout and password reset."""

    def __init__(
        self,
        db: AsyncSession,
        provider: AuthProvider,
        settings: Settings,
        notifier: TokenNotifier,
        clock: Clock = utcnow,
    ) -> None:
        self._db = db
        self._provider = provider
        self._settings = settings
        self._notifier = notifier
        self._clock = clock
        self._tokens = TokenService(db, settings, clock)
        self._audit = AuditService(db, clock)

    async def register(self, *, email: str, password: str, role: Role) -> Account:
        if role not in SELF_REGISTRATION_ROLES:
            # Checked before any lookup so the response never depends on the email.
            raise Forbidden("This role cannot be self-registered.")
        check_password_policy(password, self._settings)
        if await find_account_by_email(self._db, email) is not None:
            raise Conflict()
        account_id = uuid.uuid4()
        account = Account(
            id=account_id,
            email=email.strip(),
            email_normalized=normalize_email(email),
            hashed_password=await self._provider.create_user(
                account_id=str(account_id), email=email.strip(), password=password, role=role
            ),
            role=role,
            account_state=AccountState.UNVERIFIED,
        )
        self._db.add(account)
        try:
            await self._db.flush()
        except IntegrityError as exc:  # concurrent registration of the same email
            await self._db.rollback()
            raise Conflict() from exc
        await self._audit.record(
            action=audit.ACCOUNT_CREATED,
            actor_account_id=account.id,
            target_account_id=account.id,
            after={"role": role.value, "account_state": AccountState.UNVERIFIED.value},
        )
        token = await self._tokens.issue_verification_token(account.id)
        await self._db.commit()
        await self._notifier.send_verification(email=account.email, token=token)
        return account

    async def verify_email(self, token: str) -> Account:
        account = await self._tokens.consume_verification_token(token)
        if account.account_state is AccountState.UNVERIFIED:
            account.account_state = AccountState.ACTIVE
            await self._audit.record(
                action=audit.ACCOUNT_VERIFIED,
                actor_account_id=account.id,
                target_account_id=account.id,
                before={"account_state": AccountState.UNVERIFIED.value},
                after={"account_state": AccountState.ACTIVE.value},
            )
        await self._db.commit()
        return account

    async def resend_verification(self, email: str) -> None:
        """Issue a fresh verification token. Silent when there is nothing to verify."""
        account = await find_account_by_email(self._db, email)
        if account is None or account.account_state is not AccountState.UNVERIFIED:
            return
        token = await self._tokens.issue_verification_token(account.id)
        await self._db.commit()
        await self._notifier.send_verification(email=account.email, token=token)

    async def authenticate(
        self, *, email: str, password: str, source: str | None = None
    ) -> IssuedSession:
        account = await find_account_by_email(self._db, email)
        if account is None:
            # The provider spends the same work, so unknown emails and wrong passwords
            # take as long.
            await self._provider.check_password(
                account_id="", email=email, password=password, stored=None
            )
            await self._fail_login(email, source, reason="invalid_credentials")
            raise InvalidCredentials()
        if not account.has_password:
            # A Google-only Account: refused like a wrong password, after the same
            # work, so neither the answer nor its timing tells them apart (4.1).
            await self._provider.check_password(
                account_id=str(account.id), email=account.email, password=password, stored=None
            )
            await self._fail_login(email, source, reason="invalid_credentials")
            raise InvalidCredentials()
        if not await self._provider.check_password(
            account_id=str(account.id),
            email=account.email,
            password=password,
            stored=account.hashed_password,
        ):
            await self._fail_login(email, source, reason="invalid_credentials")
            raise InvalidCredentials()
        if account.account_state is AccountState.UNVERIFIED:
            await self._fail_login(email, source, reason="verification_required")
            raise VerificationRequired()
        if account.account_state is AccountState.DISABLED:
            await self._fail_login(email, source, reason="account_disabled")
            raise AccountDisabled()
        refresh_token = await self._tokens.issue_refresh_token(account.id)
        await self._db.commit()
        return self._issue(account, refresh_token)

    async def refresh(self, *, refresh_token: str) -> IssuedSession:
        replacement, account = await self._tokens.rotate_refresh_token(refresh_token)
        if account.account_state is not AccountState.ACTIVE:
            await self._db.rollback()
            raise AccountDisabled()
        await self._db.commit()
        return self._issue(account, replacement)

    async def logout(self, *, refresh_token: str) -> None:
        await self._tokens.revoke_refresh_token(refresh_token)
        await self._db.commit()

    async def request_password_reset(self, email: str) -> None:
        """Always succeeds, so the caller cannot learn whether the email is registered."""
        account = await find_account_by_email(self._db, email)
        if account is None:
            return
        token = await self._tokens.issue_reset_token(account.id)
        await self._db.commit()
        await self._notifier.send_password_reset(email=account.email, token=token)

    async def reset_password(self, *, token: str, new_password: str) -> None:
        await self._tokens.peek_reset_token(token)
        try:
            check_password_policy(new_password, self._settings)
        except ValidationFailed:
            await self._db.rollback()  # release the row lock; the token stays usable
            raise
        account = await self._tokens.consume_reset_token(token)
        account.hashed_password = await self._provider.set_password(
            account_id=str(account.id), email=account.email, password=new_password
        )
        await self._tokens.revoke_refresh_tokens(account.id)
        await self._audit.record(
            action=audit.PASSWORD_RESET,
            actor_account_id=account.id,
            target_account_id=account.id,
        )
        await self._db.commit()

    def _issue(self, account: Account, refresh_token: str | None) -> IssuedSession:
        return issue_session(self._provider, self._settings, account, refresh_token)

    async def _fail_login(self, email: str, source: str | None, *, reason: str) -> None:
        await self._audit.record(
            action=audit.LOGIN_FAILED,
            actor_account_id=None,
            target_account_id=None,
            after={"email": normalize_email(email), "source": source, "reason": reason},
        )
        await self._db.commit()
