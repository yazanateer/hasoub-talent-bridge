import uuid
from typing import Any
from unittest.mock import MagicMock

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.models.account import Account
from app.models.enums import AccountState, Role
from app.services import audit
from app.services.accounts import AccountService
from app.services.errors import Forbidden, ServiceError, ValidationFailed
from app.services.session import Session
from tests.conftest import rollback_session
from tests.fakes import Services, build_services, make_provider, make_settings
from tests.strategies import db_property, emails, roles

PASSWORD = "correct horse battery staple"
NON_ADMIN_ROLES = st.sampled_from([Role.CANDIDATE, Role.REFERRER])


def _session(account: Account) -> Session:
    return Session(account_id=account.id, role=account.role)


async def _seeded_admin(s: Services) -> Session:
    bootstrap = Session(account_id=uuid.uuid4(), role=Role.HL_ADMIN)
    admin = await s.accounts.admin_create_account(
        actor=bootstrap, email="root@hasoub.org", password=PASSWORD, role=Role.HL_ADMIN
    )
    return _session(admin)


# Feature: auth-and-roles, Property 15: Admin-only operations are allowed iff the actor
# is HL_Admin (denial half: rejected in the service layer before any database access)
@settings(max_examples=100)
@given(
    actor_role=NON_ADMIN_ROLES,
    target_role=roles,
    state=st.sampled_from([AccountState.ACTIVE, AccountState.DISABLED]),
    operation=st.sampled_from(["create", "role", "state"]),
)
async def test_non_admins_are_forbidden_admin_operations(
    actor_role: Role, target_role: Role, state: AccountState, operation: str
) -> None:
    db = MagicMock(spec=AsyncSession)
    service = AccountService(db, make_provider(), make_settings())
    actor = Session(account_id=uuid.uuid4(), role=actor_role)
    with pytest.raises(Forbidden):
        if operation == "create":
            await service.admin_create_account(
                actor=actor, email="new@hasoub.org", password=PASSWORD, role=target_role
            )
        elif operation == "role":
            await service.change_role(actor=actor, target=uuid.uuid4(), role=target_role)
        else:
            await service.set_account_state(actor=actor, target=uuid.uuid4(), state=state)
    assert db.method_calls == []


# Feature: auth-and-roles, Property 15: Admin-only operations are allowed iff the actor
# is HL_Admin
@pytest.mark.integration
@db_property
@given(actor_role=roles, email=emails, new_role=roles)
async def test_admin_operations_succeed_only_for_admins(
    db_engine: AsyncEngine, actor_role: Role, email: str, new_role: Role
) -> None:
    async with rollback_session(db_engine) as db:
        s = build_services(db)
        admin = await _seeded_admin(s)
        target = await s.auth.register(email=email, password=PASSWORD, role=Role.CANDIDATE)
        await s.auth.verify_email(s.notifier.last_verification(email))
        actor = (
            admin
            if actor_role is Role.HL_ADMIN
            else _session(
                await s.accounts.admin_create_account(
                    actor=admin, email=f"actor.{email}", password=PASSWORD, role=actor_role
                )
            )
        )

        if actor.is_admin:
            created = await s.accounts.admin_create_account(
                actor=actor, email=f"made.{email}", password=PASSWORD, role=Role.HL_ADMIN
            )
            assert created.role is Role.HL_ADMIN
            assert (
                await s.accounts.change_role(actor=actor, target=target.id, role=new_role)
            ).role is new_role
            disabled = await s.accounts.set_account_state(
                actor=actor, target=target.id, state=AccountState.DISABLED
            )
            assert disabled.account_state is AccountState.DISABLED
        else:
            for call in (
                s.accounts.admin_create_account(
                    actor=actor, email=f"made.{email}", password=PASSWORD, role=Role.HL_ADMIN
                ),
                s.accounts.change_role(actor=actor, target=target.id, role=new_role),
                s.accounts.set_account_state(
                    actor=actor, target=target.id, state=AccountState.DISABLED
                ),
            ):
                with pytest.raises(Forbidden):
                    await call
            await db.refresh(target)
            assert target.role is Role.CANDIDATE
            assert target.account_state is AccountState.ACTIVE
            assert await s.account(f"made.{email}") is None


@pytest.mark.integration
async def test_invalid_role_and_state_values_are_rejected(db: AsyncSession) -> None:
    s = build_services(db)
    admin = await _seeded_admin(s)
    bad_role: Any = "Root"
    with pytest.raises(ValidationFailed) as caught:
        await s.accounts.change_role(actor=admin, target=admin.account_id, role=bad_role)
    assert caught.value.field == "role"
    for bad_state in ("Unverified", "Deleted"):
        state: Any = bad_state
        with pytest.raises(ValidationFailed) as caught:
            await s.accounts.set_account_state(actor=admin, target=admin.account_id, state=state)
        assert caught.value.field == "account_state"


# Feature: auth-and-roles, Property 18: Row-level ownership rule
@pytest.mark.integration
@db_property
@given(owners=st.lists(st.sampled_from([Role.CANDIDATE, Role.REFERRER]), min_size=1, max_size=5))
async def test_row_level_ownership_rule(db_engine: AsyncEngine, owners: list[Role]) -> None:
    async with rollback_session(db_engine) as db:
        s = build_services(db)
        admin = await _seeded_admin(s)
        accounts = [
            await s.accounts.admin_create_account(
                actor=admin, email=f"user{i}@hasoub.org", password=PASSWORD, role=role
            )
            for i, role in enumerate(owners)
        ]
        everyone = {a.id for a in accounts} | {admin.account_id}
        assert {a.id for a in await s.accounts.list_accounts(actor=admin)} == everyone
        for account in accounts:
            visible = await s.accounts.list_accounts(actor=_session(account))
            assert [a.id for a in visible] == [account.id]
            # Filtering by someone else's email still yields nothing for a non-admin.
            other = next((a for a in accounts if a.id != account.id), None)
            if other is not None:
                assert (
                    await s.accounts.list_accounts(actor=_session(account), email=other.email) == []
                )


# Feature: auth-and-roles, Property 19: Every state and role transition produces an
# audit entry
@pytest.mark.integration
@db_property
@given(email=emails, new_role=roles, wrong=st.text(min_size=1, max_size=20))
async def test_every_transition_produces_one_audit_entry(
    db_engine: AsyncEngine, email: str, new_role: Role, wrong: str
) -> None:
    async with rollback_session(db_engine) as db:
        s = build_services(db)
        admin = await _seeded_admin(s)
        account = await s.auth.register(email=email, password=PASSWORD, role=Role.CANDIDATE)
        await s.auth.verify_email(s.notifier.last_verification(email))
        await s.accounts.change_role(actor=admin, target=account.id, role=new_role)
        await s.accounts.set_account_state(
            actor=admin, target=account.id, state=AccountState.DISABLED
        )
        await s.accounts.set_account_state(
            actor=admin, target=account.id, state=AccountState.ACTIVE
        )
        if wrong != PASSWORD:
            with pytest.raises(ServiceError):
                await s.auth.authenticate(email=email, password=wrong)

        entries = [e for e in await s.audit_entries() if e.target_account_id in (account.id, None)]
        actions = sorted(e.action for e in entries)
        expected = [
            audit.ACCOUNT_CREATED,
            audit.ACCOUNT_VERIFIED,
            audit.STATE_CHANGED,
            audit.STATE_CHANGED,
        ]
        if new_role is not Role.CANDIDATE:
            expected.append(audit.ROLE_CHANGED)
        if wrong != PASSWORD:
            expected.append(audit.LOGIN_FAILED)
        assert actions == sorted(expected)
        for entry in entries:
            assert entry.created_at is not None
            assert PASSWORD not in str([entry.before, entry.after])
        by_action = {e.action: e for e in entries}
        assert by_action[audit.ACCOUNT_CREATED].actor_account_id == account.id
        if new_role is not Role.CANDIDATE:
            role_entry = by_action[audit.ROLE_CHANGED]
            assert role_entry.actor_account_id == admin.account_id
            assert role_entry.before == {"role": "Candidate"}
            assert role_entry.after == {"role": new_role.value}
        state_entries = [e for e in entries if e.action == audit.STATE_CHANGED]
        assert {(e.before or {}).get("account_state") for e in state_entries} == {
            "Active",
            "Disabled",
        }
        assert all(e.actor_account_id == admin.account_id for e in state_entries)
