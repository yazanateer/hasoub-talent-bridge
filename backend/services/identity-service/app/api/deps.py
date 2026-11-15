import uuid
from collections.abc import Awaitable, Callable

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock, utcnow
from app.core.config import Settings, get_settings
from app.db.session import get_session
from app.models.account import Account
from app.models.enums import AccountState, Role
from app.services.accounts import AccountService
from app.services.auth import AuthService
from app.services.auth_provider import AuthProvider, InvalidTokenError
from app.services.errors import AuthenticationRequired, Forbidden
from app.services.notifications import TokenNotifier
from app.services.referrer_notifications import ReferrerNotifier
from app.services.referrers import ReferrerService
from app.services.session import Session

AccountLookup = Callable[[uuid.UUID], Awaitable[Account | None]]

_bearer = HTTPBearer(auto_error=False, description="Access token from POST /auth/login")


def get_auth_provider(request: Request) -> AuthProvider:
    provider: AuthProvider = request.app.state.auth_provider
    return provider


def get_token_notifier(request: Request) -> TokenNotifier:
    notifier: TokenNotifier = request.app.state.token_notifier
    return notifier


def get_referrer_notifier(request: Request) -> ReferrerNotifier:
    notifier: ReferrerNotifier = request.app.state.referrer_notifier
    return notifier


def get_clock() -> Clock:
    return utcnow


def get_account_lookup(db: AsyncSession = Depends(get_session)) -> AccountLookup:  # noqa: B008
    async def lookup(account_id: uuid.UUID) -> Account | None:
        return await db.get(Account, account_id)

    return lookup


async def get_current_session(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),  # noqa: B008
    provider: AuthProvider = Depends(get_auth_provider),  # noqa: B008
    lookup: AccountLookup = Depends(get_account_lookup),  # noqa: B008
) -> Session:
    """Authenticate the request (401 on any failure). Runs before every role check."""
    if credentials is None or not credentials.credentials:
        raise AuthenticationRequired()
    try:
        claims = provider.verify_access_token(credentials.credentials)
        account_id = uuid.UUID(claims.sub)
    except (InvalidTokenError, ValueError) as exc:
        raise AuthenticationRequired("The access token is invalid or has expired.") from exc
    account = await lookup(account_id)
    if account is None or account.account_state is not AccountState.ACTIVE:
        raise AuthenticationRequired()
    # The account row is the source of truth for the role; a role change takes
    # effect immediately rather than when the access token expires.
    return Session(account_id=account.id, role=account.role)


def require_role(*allowed: Role) -> Callable[..., Awaitable[Session]]:
    """Router-level role check. Depends on get_current_session, so 401 precedes 403."""
    permitted = frozenset(allowed)

    async def check(session: Session = Depends(get_current_session)) -> Session:  # noqa: B008
        if session.role not in permitted:
            raise Forbidden()
        return session

    return check


def get_auth_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    provider: AuthProvider = Depends(get_auth_provider),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
    notifier: TokenNotifier = Depends(get_token_notifier),  # noqa: B008
    clock: Clock = Depends(get_clock),  # noqa: B008
) -> AuthService:
    return AuthService(db, provider, settings, notifier, clock)


def get_account_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    provider: AuthProvider = Depends(get_auth_provider),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
    clock: Clock = Depends(get_clock),  # noqa: B008
) -> AccountService:
    return AccountService(db, provider, settings, clock)


def get_referrer_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    notifier: ReferrerNotifier = Depends(get_referrer_notifier),  # noqa: B008
    clock: Clock = Depends(get_clock),  # noqa: B008
) -> ReferrerService:
    return ReferrerService(db, notifier, clock)
