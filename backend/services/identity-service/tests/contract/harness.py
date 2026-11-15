"""A DB-backed ASGI client for provider contract tests (integration)."""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.api.deps import get_clock
from app.core.config import get_settings
from app.db.session import get_session
from app.main import create_app
from app.models.account import Account
from app.models.enums import AccountState, ApprovalState, Role
from app.models.referrer_profile import ReferrerProfile
from app.services.referrer_notifications import LoggingReferrerNotifier
from tests.conftest import rollback_session
from tests.fakes import FakeClock, make_provider, make_settings

INTERNAL_KEY = "contract-test-internal-key"


@dataclass
class ProviderHarness:
    client: AsyncClient
    db: AsyncSession
    clock: FakeClock

    async def account(self, role: Role, *, state: AccountState = AccountState.ACTIVE) -> Account:
        email = f"{uuid.uuid4().hex[:10]}@example.com"
        account = Account(
            id=uuid.uuid4(),
            email=email,
            email_normalized=email,
            hashed_password="-",
            role=role,
            account_state=state,
            preferred_locale="ar",
        )
        self.db.add(account)
        await self.db.flush()
        return account

    async def profile(self, account: Account, state: ApprovalState) -> ReferrerProfile:
        now = self.clock()
        profile = ReferrerProfile(
            account_id=account.id,
            full_name="Sara Haddad",
            company_name="Acme",
            job_title="Staff Engineer",
            profile_url=None,
            approval_state=state,
            decline_message="not now" if state is ApprovalState.DECLINED else None,
            created_at=now,
            updated_at=now,
        )
        self.db.add(profile)
        await self.db.flush()
        return profile


@asynccontextmanager
async def provider_harness(
    db_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[ProviderHarness]:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://unused:unused@localhost/unused")
    get_settings.cache_clear()
    settings = make_settings(identity_internal_api_key=INTERNAL_KEY)
    clock = FakeClock()
    app = create_app()
    get_settings.cache_clear()
    app.state.auth_provider = make_provider(clock)
    app.state.referrer_notifier = LoggingReferrerNotifier()
    async with rollback_session(db_engine) as db:

        async def session_override() -> AsyncIterator[AsyncSession]:
            yield db

        app.dependency_overrides[get_session] = session_override
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_clock] = lambda: clock
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            yield ProviderHarness(client=client, db=db, clock=clock)


def bearer_for(clock: FakeClock, account: Account) -> dict[str, str]:
    token = make_provider(clock).issue_access_token(account_id=str(account.id), role=account.role)
    return {"Authorization": f"Bearer {token}"}
