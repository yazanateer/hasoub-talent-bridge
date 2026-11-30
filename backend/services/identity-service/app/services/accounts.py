import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import Select, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock, utcnow
from app.core.config import Settings
from app.models.account import Account
from app.models.enums import AccountState, Role
from app.services import audit
from app.services.audit import AuditService
from app.services.auth import find_account_by_email
from app.services.auth_provider import AuthProvider
from app.services.errors import Conflict, Forbidden, NotFound, ValidationFailed
from app.services.passwords import check_password_policy, normalize_email
from app.services.session import Session
from app.services.tokens import TokenService

# States an admin may set directly. Unverified is reached only by registration.
ADMIN_SETTABLE_STATES = frozenset({AccountState.ACTIVE, AccountState.DISABLED})


@dataclass(frozen=True)
class AccountContact:
    """The only account facts the internal contact lookup returns."""

    email: str
    preferred_locale: str


def _require_admin(actor: Session) -> None:
    # Service-layer check, independent of the router's require_role dependency.
    if not actor.is_admin:
        raise Forbidden()


class AccountService:
    """Admin account operations and the account row-level ownership rule."""

    def __init__(
        self,
        db: AsyncSession,
        provider: AuthProvider,
        settings: Settings,
        clock: Clock = utcnow,
    ) -> None:
        self._db = db
        self._provider = provider
        self._settings = settings
        self._audit = AuditService(db, clock)
        self._tokens = TokenService(db, settings, clock)

    def visible_accounts(self, *, actor: Session, query: Select[Account]) -> Select[Account]:
        """Apply the row-level rule: admins see every account, others only their own."""
        if actor.is_admin:
            return query
        return query.where(Account.id == actor.account_id)

    async def list_accounts(self, *, actor: Session, email: str | None = None) -> Sequence[Account]:
        query = select(Account).order_by(Account.created_at, Account.id)
        if email:
            query = query.where(Account.email_normalized == normalize_email(email))
        result = await self._db.scalars(self.visible_accounts(actor=actor, query=query))
        return result.all()

    async def get_account(self, *, actor: Session, account_id: uuid.UUID) -> Account:
        query = select(Account).where(Account.id == account_id)
        account = await self._db.scalar(self.visible_accounts(actor=actor, query=query))
        if account is None:
            raise NotFound()
        return account

    async def get_contact(self, *, account_id: uuid.UUID) -> AccountContact:
        """Email and preferred locale of an Active account, for a trusted service caller.

        No actor and no row-level rule: the caller authenticated with the internal
        API key. Unknown and non-Active accounts are both NotFound.
        """
        account = await self._db.get(Account, account_id)
        if account is None or account.account_state is not AccountState.ACTIVE:
            raise NotFound()
        return AccountContact(email=account.email, preferred_locale=account.preferred_locale)

    async def active_admin_contacts(self) -> Sequence[tuple[uuid.UUID, AccountContact]]:
        """Id, email and locale of every Active HL_Admin, ordered by id (threads 14.11).

        For a trusted service caller (internal API key); no actor, no row-level rule.
        """
        rows = await self._db.scalars(
            select(Account)
            .where(Account.role == Role.HL_ADMIN, Account.account_state == AccountState.ACTIVE)
            .order_by(Account.id)
        )
        return [
            (a.id, AccountContact(email=a.email, preferred_locale=a.preferred_locale))
            for a in rows.all()
        ]

    async def admin_create_account(
        self, *, actor: Session, email: str, password: str, role: Role
    ) -> Account:
        _require_admin(actor)
        role = _parse_role(role)
        check_password_policy(password, self._settings)
        if await find_account_by_email(self._db, email) is not None:
            raise Conflict()
        # Created by an admin, so the account starts Active without email verification.
        account_id = uuid.uuid4()
        account = Account(
            id=account_id,
            email=email.strip(),
            email_normalized=normalize_email(email),
            hashed_password=await self._provider.create_user(
                account_id=str(account_id), email=email.strip(), password=password, role=role
            ),
            role=role,
            account_state=AccountState.ACTIVE,
        )
        self._db.add(account)
        try:
            await self._db.flush()
        except IntegrityError as exc:
            await self._db.rollback()
            raise Conflict() from exc
        await self._audit.record(
            action=audit.ACCOUNT_CREATED,
            actor_account_id=actor.account_id,
            target_account_id=account.id,
            after={"role": role.value, "account_state": AccountState.ACTIVE.value},
        )
        await self._db.commit()
        return account

    async def change_role(self, *, actor: Session, target: uuid.UUID, role: Role) -> Account:
        _require_admin(actor)
        role = _parse_role(role)
        account = await self._load_for_update(target)
        previous = account.role
        if previous is not role:
            account.role = role
            await self._audit.record(
                action=audit.ROLE_CHANGED,
                actor_account_id=actor.account_id,
                target_account_id=account.id,
                before={"role": previous.value},
                after={"role": role.value},
            )
        await self._db.commit()
        return account

    async def set_account_state(
        self, *, actor: Session, target: uuid.UUID, state: AccountState
    ) -> Account:
        _require_admin(actor)
        try:
            state = AccountState(state)
        except ValueError as exc:
            raise ValidationFailed("Unknown account state.", field="account_state") from exc
        if state not in ADMIN_SETTABLE_STATES:
            raise ValidationFailed(
                "Account state can only be set to Active or Disabled.", field="account_state"
            )
        account = await self._load_for_update(target)
        previous = account.account_state
        if previous is not state:
            account.account_state = state
            if state is AccountState.DISABLED:
                await self._tokens.revoke_refresh_tokens(account.id)
            await self._audit.record(
                action=audit.STATE_CHANGED,
                actor_account_id=actor.account_id,
                target_account_id=account.id,
                before={"account_state": previous.value},
                after={"account_state": state.value},
            )
        await self._db.commit()
        return account

    async def _load_for_update(self, account_id: uuid.UUID) -> Account:
        account = await self._db.scalar(
            select(Account).where(Account.id == account_id).with_for_update()
        )
        if account is None:
            raise NotFound()
        return account


def _parse_role(role: Role | str) -> Role:
    try:
        return Role(role)
    except ValueError as exc:
        raise ValidationFailed("Unknown role.", field="role") from exc
