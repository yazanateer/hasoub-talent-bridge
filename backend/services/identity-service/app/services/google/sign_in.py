"""Which Account a sign-in with Google reaches, and nothing else (google-sign-in 2, 3, 4, 6).

``complete`` takes the browser's callback: it claims the attempt (same browser,
once, in time), asks the provider for the verified identity, and then decides.
The decision uses only Google's account id and the verified email, never a value
the browser supplies (6.6), and never reads a Role from Google (2.9):

1. An email Google did not verify is refused (6.5).
2. A Google account already linked reaches its Account (2.1).
3. Otherwise an Account with the same email is linked, when automatic linking is
   on (2.3); an ``Unverified`` one is activated and its earlier password
   invalidated, because that password was chosen before anyone proved the email
   (2.6, 2.7). Its owner is told by email (2.5).
4. A ``Disabled`` Account, or an HL_Admin while admins may not use Google, is
   refused (2.8).
5. With no Account: a sign-up creates a Candidate or a Referrer Account, never an
   HL_Admin (3.1, 3.4); a sign-in asks for the Role first (3.2).

Every refusal is ``GoogleSignInFailed`` with one public message and is audited
without an email or a Google id (7.3, 7.5, 5.7). A sign-in reaches the same
Session as a password sign-in (2.2).
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock, utcnow
from app.core.config import Settings
from app.models.account import Account
from app.models.enums import AccountState, Role
from app.models.google_attempt import GoogleAttempt
from app.models.linked_identity import GOOGLE, LinkedIdentity
from app.services import audit
from app.services.audit import AuditService
from app.services.auth import IssuedSession, find_account_by_email, issue_session
from app.services.auth_provider import AuthProvider
from app.services.auth_provider.google import (
    GoogleIdentity,
    GoogleIdentityProvider,
    GoogleRefused,
    GoogleUnavailable,
    redirect_uri,
)
from app.services.errors import (
    Forbidden,
    GoogleLinkRequired,
    GoogleSignInFailed,
    NotFound,
    PasswordRequired,
)
from app.services.google.attempts import (
    SIGN_UP_ROLES,
    GoogleAttemptStore,
    Intent,
    StartedAttempt,
)
from app.services.passwords import normalize_email
from app.services.tokens import TokenService

METHOD = {"method": "google"}


class SignInMethodNotifier(Protocol):
    """Tells an Account's owner that Google sign-in was added (2.5); task 3.3 sends it."""

    async def send_sign_in_method_added(self, *, email: str, added_at: datetime) -> None: ...


@dataclass(frozen=True)
class Started:
    attempt: StartedAttempt
    authorization_url: str


@dataclass(frozen=True)
class SignedIn:
    session: IssuedSession
    new_account: bool
    return_to: str | None
    # Google's display name, offered to prefill a new Account's registration form (3.7).
    name: str | None = None


@dataclass(frozen=True)
class ChooseRole:
    ticket: str
    name: str | None


@dataclass(frozen=True)
class Linked:
    account_id: uuid.UUID


Outcome = SignedIn | ChooseRole | Linked


@dataclass(frozen=True)
class _Notice:
    email: str
    added_at: datetime


class GoogleSignInService:
    def __init__(
        self,
        db: AsyncSession,
        settings: Settings,
        google: GoogleIdentityProvider,
        auth_provider: AuthProvider,
        notifier: SignInMethodNotifier,
        clock: Clock = utcnow,
    ) -> None:
        self._db = db
        self._settings = settings
        self._google = google
        self._auth_provider = auth_provider
        self._notifier = notifier
        self._clock = clock
        self._attempts = GoogleAttemptStore(db, settings, clock)
        self._tokens = TokenService(db, settings, clock)
        self._audit = AuditService(db, clock)

    # --- the flow ------------------------------------------------------------------

    async def start(
        self,
        *,
        intent: Intent,
        role: Role | None = None,
        return_to: str | None = None,
        account_id: uuid.UUID | None = None,
    ) -> Started:
        """Open an attempt and the Google URL to send the browser to."""
        if intent == "sign_up" and role not in SIGN_UP_ROLES:
            raise Forbidden("This role cannot be self-registered.")
        attempt = await self._attempts.start(
            intent=intent, role=role, return_to=return_to, account_id=account_id
        )
        await self._db.commit()
        url = self._google.authorization_url(
            state=attempt.state,
            nonce=attempt.nonce,
            code_challenge=attempt.code_challenge,
            redirect_uri=redirect_uri(self._settings),
        )
        return Started(attempt=attempt, authorization_url=url)

    async def complete(self, *, state: str, binding: str | None, code: str) -> Outcome:
        """The callback: claim the attempt, read the identity, decide."""
        try:
            attempt = await self._attempts.claim(state=state, binding=binding)
        except GoogleSignInFailed as refused:
            await self._db.rollback()
            await self._fail(refused.reason)
            raise
        # Mark the attempt used before talking to Google: a replay fails even if
        # the exchange below does.
        verifier, nonce = attempt.code_verifier, attempt.nonce
        await self._attempts.finish(attempt)
        await self._db.commit()
        assert verifier is not None and nonce is not None  # claim() refuses otherwise
        try:
            identity = await self._google.exchange(
                code=code,
                code_verifier=verifier,
                redirect_uri=redirect_uri(self._settings),
                nonce=nonce,
            )
        except GoogleRefused:
            await self._fail("google_refused")
            raise GoogleSignInFailed("google_refused") from None
        except GoogleUnavailable:
            await self._fail("google_unavailable")
            raise
        return await self._decide(identity, attempt)

    async def choose_role(self, *, ticket: str, role: Role) -> SignedIn:
        """Create the Account a sign-in left waiting for its Role (3.2, 3.3)."""
        if role not in SIGN_UP_ROLES:
            raise Forbidden("This role cannot be self-registered.")
        try:
            pending = await self._attempts.redeem_ticket(ticket)
            # The email may have been taken, or the Google account linked, meanwhile.
            if await self._linked(pending.identity.subject) is not None:
                raise GoogleSignInFailed("linked_meanwhile")
            if await find_account_by_email(self._db, pending.identity.email) is not None:
                raise GoogleSignInFailed("registered_meanwhile")
            account = await self._create_account(pending.identity, role)
            session = await self._session(account)
            await self._db.commit()
        except GoogleSignInFailed as refused:
            await self._db.rollback()
            await self._fail(refused.reason)
            raise
        return SignedIn(
            session=session,
            new_account=True,
            return_to=pending.return_to,
            name=pending.identity.name,
        )

    async def unlink(self, *, account_id: uuid.UUID) -> None:
        """Remove Google sign-in, only while a password remains (4.4, 4.5)."""
        account = await self._db.get(Account, account_id)
        if account is None:
            raise NotFound()
        link = await self._db.scalar(
            select(LinkedIdentity).where(
                LinkedIdentity.account_id == account_id, LinkedIdentity.provider == GOOGLE
            )
        )
        if link is None:
            return
        if not account.has_password:
            raise PasswordRequired()
        await self._db.delete(link)
        await self._audit.record(
            action=audit.GOOGLE_UNLINKED,
            actor_account_id=account_id,
            target_account_id=account_id,
            after=METHOD,
        )
        await self._db.commit()

    # --- the decision --------------------------------------------------------------

    async def _decide(self, identity: GoogleIdentity, attempt: GoogleAttempt) -> Outcome:
        notice: _Notice | None = None
        try:
            if not identity.email_verified:
                raise GoogleSignInFailed("email_not_verified")
            if attempt.intent == "link":
                outcome: Outcome
                outcome, notice = await self._link_signed_in(identity, attempt)
            else:
                outcome, notice = await self._sign_in(identity, attempt)
            await self._db.commit()
        except GoogleSignInFailed as refused:
            await self._db.rollback()
            await self._fail(refused.reason)
            raise
        except IntegrityError:
            # A concurrent sign-in created the same Account or link first.
            await self._db.rollback()
            await self._fail("conflict")
            raise GoogleSignInFailed("conflict") from None
        if notice is not None:
            await self._notifier.send_sign_in_method_added(
                email=notice.email, added_at=notice.added_at
            )
        return outcome

    async def _sign_in(
        self, identity: GoogleIdentity, attempt: GoogleAttempt
    ) -> tuple[Outcome, _Notice | None]:
        notice: _Notice | None = None
        link = await self._linked(identity.subject)
        if link is not None:
            account = await self._db.get(Account, link.account_id)
            if account is None:  # the cascade makes this unreachable; refuse anyway
                raise GoogleSignInFailed("unknown_account")
        else:
            found = await find_account_by_email(self._db, identity.email)
            if found is None:
                return await self._new_account(identity, attempt), None
            account = found
            self._check_may_sign_in(account)
            if not self._settings.google_auto_link:
                await self._fail("link_required")
                raise GoogleLinkRequired()
            if account.account_state is AccountState.UNVERIFIED:
                await self._activate(account)
            notice = await self._create_link(account, identity)
        self._check_may_sign_in(account)
        session = await self._session(account)
        return SignedIn(session=session, new_account=False, return_to=attempt.return_to), notice

    async def _new_account(self, identity: GoogleIdentity, attempt: GoogleAttempt) -> Outcome:
        if attempt.intent == "sign_up" and attempt.role in SIGN_UP_ROLES:
            account = await self._create_account(identity, attempt.role)
            session = await self._session(account)
            return SignedIn(
                session=session,
                new_account=True,
                return_to=attempt.return_to,
                name=identity.name,
            )
        ticket = await self._attempts.issue_ticket(attempt, identity)
        return ChooseRole(ticket=ticket, name=identity.name)

    async def _link_signed_in(
        self, identity: GoogleIdentity, attempt: GoogleAttempt
    ) -> tuple[Outcome, _Notice | None]:
        """Google added from the account page by a signed-in person (4.6)."""
        account = await self._db.get(Account, attempt.account_id) if attempt.account_id else None
        if account is None:
            raise GoogleSignInFailed("unknown_account")
        self._check_may_sign_in(account)
        link = await self._linked(identity.subject)
        if link is not None:
            if link.account_id != account.id:
                raise GoogleSignInFailed("linked_elsewhere")
            return Linked(account_id=account.id), None
        notice = await self._create_link(account, identity)
        return Linked(account_id=account.id), notice

    # --- steps ---------------------------------------------------------------------

    def _check_may_sign_in(self, account: Account) -> None:
        if account.account_state is AccountState.DISABLED:
            raise GoogleSignInFailed("disabled")
        if account.role is Role.HL_ADMIN and not self._settings.google_admin_allowed:
            raise GoogleSignInFailed("admin_not_allowed")

    async def _linked(self, subject: str) -> LinkedIdentity | None:
        return await self._db.scalar(
            select(LinkedIdentity).where(
                LinkedIdentity.provider == GOOGLE, LinkedIdentity.subject == subject
            )
        )

    async def _activate(self, account: Account) -> None:
        """Google proved the email of an Unverified Account (2.6, 2.7)."""
        account.account_state = AccountState.ACTIVE
        account.hashed_password = await self._auth_provider.set_password(
            account_id=str(account.id), email=account.email, password=None
        )
        await self._tokens.revoke_refresh_tokens(account.id)
        await self._audit.record(
            action=audit.ACCOUNT_VERIFIED,
            actor_account_id=account.id,
            target_account_id=account.id,
            before={"account_state": AccountState.UNVERIFIED.value},
            after={"account_state": AccountState.ACTIVE.value, **METHOD},
        )
        await self._audit.record(
            action=audit.PASSWORD_INVALIDATED,
            actor_account_id=account.id,
            target_account_id=account.id,
            after=METHOD,
        )

    async def _create_link(self, account: Account, identity: GoogleIdentity) -> _Notice:
        now = self._clock()
        self._db.add(
            LinkedIdentity(
                id=uuid.uuid4(),
                account_id=account.id,
                provider=GOOGLE,
                subject=identity.subject,
                linked_at=now,
            )
        )
        await self._db.flush()
        await self._audit.record(
            action=audit.GOOGLE_LINKED,
            actor_account_id=account.id,
            target_account_id=account.id,
            after=METHOD,
        )
        return _Notice(email=account.email, added_at=now)

    async def _create_account(self, identity: GoogleIdentity, role: Role) -> Account:
        if role not in SIGN_UP_ROLES:  # the last guard before an Account exists (3.4)
            raise GoogleSignInFailed("role_not_allowed")
        account_id = uuid.uuid4()
        account = Account(
            id=account_id,
            email=identity.email.strip(),
            email_normalized=normalize_email(identity.email),
            # A Google-only Account has no usable password.
            hashed_password=await self._auth_provider.create_user(
                account_id=str(account_id), email=identity.email.strip(), password=None, role=role
            ),
            role=role,
            account_state=AccountState.ACTIVE,
        )
        self._db.add(account)
        await self._db.flush()
        await self._audit.record(
            action=audit.ACCOUNT_CREATED,
            actor_account_id=account.id,
            target_account_id=account.id,
            after={"role": role.value, "account_state": AccountState.ACTIVE.value, **METHOD},
        )
        await self._create_link(account, identity)
        return account

    async def _session(self, account: Account) -> IssuedSession:
        refresh_token = await self._tokens.issue_refresh_token(account.id)
        return issue_session(self._auth_provider, self._settings, account, refresh_token)

    async def _fail(self, reason: str) -> None:
        await self._audit.record(
            action=audit.LOGIN_FAILED,
            actor_account_id=None,
            target_account_id=None,
            after={**METHOD, "reason": reason},
        )
        await self._db.commit()
