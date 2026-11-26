"""Test doubles shared across the suite."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.account import Account
from app.models.audit_log import AuditLog
from app.services.accounts import AccountService
from app.services.auth import AuthService, find_account_by_email
from app.services.auth_provider import LocalAuthProvider

TEST_SECRET = "test-secret-not-used-anywhere-else-0123456789"
TEST_ISSUER = "identity-service-test"
TEST_ACCESS_TTL = 900


class FakeClock:
    """A controllable clock; call it to read the time, ``advance`` to move it."""

    def __init__(self, start: datetime | None = None) -> None:
        self.now = start or datetime(2026, 10, 17, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


def make_provider(clock: FakeClock | None = None) -> LocalAuthProvider:
    return LocalAuthProvider(
        jwt_secret=TEST_SECRET,
        issuer=TEST_ISSUER,
        access_token_ttl_seconds=TEST_ACCESS_TTL,
        clock=clock or FakeClock(),
        bcrypt_rounds=4,
    )


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "database_url": "postgresql+asyncpg://x:x@localhost/x",
        "auth_jwt_secret": TEST_SECRET,
        "auth_jwt_issuer": TEST_ISSUER,
        "auth_access_token_ttl_seconds": TEST_ACCESS_TTL,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)  # type: ignore[arg-type]


class RecordingNotifier:
    """Captures issued tokens instead of delivering them."""

    def __init__(self) -> None:
        self.verification: dict[str, list[str]] = {}
        self.reset: dict[str, list[str]] = {}
        self.sign_in_method_added: list[tuple[str, datetime]] = []

    async def send_verification(self, *, email: str, token: str) -> None:
        self.verification.setdefault(email.lower(), []).append(token)

    async def send_password_reset(self, *, email: str, token: str) -> None:
        self.reset.setdefault(email.lower(), []).append(token)

    async def send_sign_in_method_added(self, *, email: str, added_at: datetime) -> None:
        self.sign_in_method_added.append((email.lower(), added_at))

    def last_verification(self, email: str) -> str:
        return self.verification[email.lower()][-1]

    def last_reset(self, email: str) -> str:
        return self.reset[email.lower()][-1]


@dataclass
class Services:
    db: AsyncSession
    clock: FakeClock
    provider: LocalAuthProvider
    notifier: RecordingNotifier
    settings: Settings
    auth: AuthService
    accounts: AccountService

    async def audit_entries(self, action: str | None = None) -> list[AuditLog]:
        query = select(AuditLog).order_by(AuditLog.created_at, AuditLog.id)
        if action:
            query = query.where(AuditLog.action == action)
        return list((await self.db.scalars(query)).all())

    async def account(self, email: str) -> Account | None:
        return await find_account_by_email(self.db, email)


def build_services(db: AsyncSession, **settings_overrides: object) -> Services:
    clock = FakeClock()
    provider = make_provider(clock)
    notifier = RecordingNotifier()
    settings = make_settings(**settings_overrides)
    return Services(
        db=db,
        clock=clock,
        provider=provider,
        notifier=notifier,
        settings=settings,
        auth=AuthService(db, provider, settings, notifier, clock),
        accounts=AccountService(db, provider, settings, clock),
    )
