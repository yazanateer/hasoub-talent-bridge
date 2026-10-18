import pytest
from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.models.account import Account
from app.models.enums import AccountState, Role
from app.services import audit
from app.services.errors import ValidationFailed
from app.services.seed import seed_admin
from tests.conftest import rollback_session
from tests.fakes import build_services, make_settings
from tests.strategies import case_variant, db_property, emails

pytestmark = pytest.mark.integration

PASSWORD = "correct horse battery staple"


# Feature: auth-and-roles, Property 13: Seed-admin provisioning is idempotent
@db_property
@given(email=emails, runs=st.integers(1, 4), flips=st.lists(st.booleans(), min_size=1))
async def test_seed_admin_is_idempotent(
    db_engine: AsyncEngine, email: str, runs: int, flips: list[bool]
) -> None:
    async with rollback_session(db_engine) as db:
        s = build_services(db)
        results = []
        for run in range(runs):
            # Later runs may present the email in another case; still the same admin.
            seed_email = email if run == 0 else case_variant(email, flips)
            settings = make_settings(seed_admin_email=seed_email, seed_admin_password=PASSWORD)
            results.append(await seed_admin(db, s.provider, settings, s.clock))
        assert [r.created for r in results] == [True] + [False] * (runs - 1)
        assert await db.scalar(select(func.count()).select_from(Account)) == 1
        account = results[0].account
        assert account.role is Role.HL_ADMIN
        assert account.account_state is AccountState.ACTIVE
        assert s.provider.verify_password(PASSWORD, account.hashed_password)
        [entry] = await s.audit_entries(audit.ACCOUNT_CREATED)
        assert entry.actor_account_id == account.id == entry.target_account_id


async def test_seed_admin_can_log_in(db: AsyncSession) -> None:
    s = build_services(db)
    settings = make_settings(seed_admin_email="root@hasoub.org", seed_admin_password=PASSWORD)
    await seed_admin(db, s.provider, settings, s.clock)
    session = await s.auth.authenticate(email="root@hasoub.org", password=PASSWORD)
    assert session.account.role is Role.HL_ADMIN


async def test_seed_admin_requires_configured_credentials(db: AsyncSession) -> None:
    s = build_services(db)
    for settings, field in (
        (make_settings(seed_admin_password=PASSWORD), "SEED_ADMIN_EMAIL"),
        (make_settings(seed_admin_email="root@hasoub.org"), "SEED_ADMIN_PASSWORD"),
        (
            make_settings(seed_admin_email="root@hasoub.org", seed_admin_password="short"),
            "SEED_ADMIN_PASSWORD",
        ),
    ):
        with pytest.raises(ValidationFailed) as caught:
            await seed_admin(db, s.provider, settings, s.clock)
        assert caught.value.field == field
    assert await db.scalar(select(func.count()).select_from(Account)) == 0
