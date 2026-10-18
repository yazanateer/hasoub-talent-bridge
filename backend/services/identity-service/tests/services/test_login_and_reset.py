import json
import uuid

import pytest
from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.models.enums import AccountState, Role
from app.services import audit
from app.services.errors import (
    AccountDisabled,
    InvalidCredentials,
    ServiceError,
    ValidationFailed,
    VerificationRequired,
)
from app.services.session import Session
from tests.conftest import rollback_session
from tests.fakes import Services, build_services
from tests.strategies import db_property, emails, valid_passwords

pytestmark = pytest.mark.integration

PASSWORD = "correct horse battery staple"
ADMIN = Session(account_id=uuid.uuid4(), role=Role.HL_ADMIN)


async def _active_account(s: Services, email: str, password: str = PASSWORD) -> None:
    await s.auth.register(email=email, password=password, role=Role.REFERRER)
    await s.auth.verify_email(s.notifier.last_verification(email))


def _shape(exc: ServiceError) -> tuple[type, str, str, str | None]:
    return (type(exc), exc.code, exc.message, exc.field)


async def test_login_issues_access_token_with_account_and_role(db: AsyncSession) -> None:
    s = build_services(db)
    await _active_account(s, "ok@hasoub.org")
    session = await s.auth.authenticate(email="OK@hasoub.org", password=PASSWORD)
    claims = s.provider.verify_access_token(session.access_token)
    assert claims.sub == str(session.account.id)
    assert claims.role is Role.REFERRER
    assert claims.exp - claims.iat == s.settings.auth_access_token_ttl_seconds
    assert session.refresh_token is not None


# Feature: auth-and-roles, Property 9: Unverified and Disabled accounts cannot log in
@db_property
@given(email=emails, state=st.sampled_from([AccountState.UNVERIFIED, AccountState.DISABLED]))
async def test_unverified_and_disabled_accounts_cannot_log_in(
    db_engine: AsyncEngine, email: str, state: AccountState
) -> None:
    async with rollback_session(db_engine) as db:
        s = build_services(db)
        account = await s.auth.register(email=email, password=PASSWORD, role=Role.CANDIDATE)
        expected: type[ServiceError] = VerificationRequired
        if state is AccountState.DISABLED:
            await s.auth.verify_email(s.notifier.last_verification(email))
            await s.accounts.set_account_state(actor=ADMIN, target=account.id, state=state)
            expected = AccountDisabled
        with pytest.raises(expected):
            await s.auth.authenticate(email=email, password=PASSWORD)
        [entry] = await s.audit_entries(audit.LOGIN_FAILED)
        assert entry.after is not None and entry.after["email"] == email


# Feature: auth-and-roles, Property 10: No account-existence disclosure
@db_property
@given(registered=emails, unknown=emails, wrong=valid_passwords)
async def test_no_account_existence_disclosure(
    db_engine: AsyncEngine, registered: str, unknown: str, wrong: str
) -> None:
    if unknown == registered or wrong == PASSWORD:
        return
    async with rollback_session(db_engine) as db:
        s = build_services(db)
        await _active_account(s, registered)

        with pytest.raises(InvalidCredentials) as unknown_email:
            await s.auth.authenticate(email=unknown, password=PASSWORD, source="203.0.113.9")
        with pytest.raises(InvalidCredentials) as wrong_password:
            await s.auth.authenticate(email=registered, password=wrong, source="203.0.113.9")
        assert _shape(unknown_email.value) == _shape(wrong_password.value)

        # Reset requests acknowledge identically: neither raises.
        await s.auth.request_password_reset(registered)
        await s.auth.request_password_reset(unknown)
        assert registered in s.notifier.reset
        assert unknown not in s.notifier.reset

        failures = await s.audit_entries(audit.LOGIN_FAILED)
        assert sorted(f.after["email"] for f in failures if f.after) == sorted(
            [unknown, registered]
        )
        assert all(f.after and f.after["source"] == "203.0.113.9" for f in failures)
        assert all(f.after and set(f.after) == {"email", "source", "reason"} for f in failures)


# Feature: auth-and-roles, Property 12: Password reset round-trip updates the credential
# and invalidates the token
@db_property
@given(email=emails, new_password=valid_passwords)
async def test_password_reset_round_trip(
    db_engine: AsyncEngine, email: str, new_password: str
) -> None:
    if new_password == PASSWORD:
        return
    async with rollback_session(db_engine) as db:
        s = build_services(db)
        await _active_account(s, email)
        await s.auth.request_password_reset(email)
        await s.auth.reset_password(token=s.notifier.last_reset(email), new_password=new_password)
        session = await s.auth.authenticate(email=email, password=new_password)
        assert session.account.email_normalized == email
        with pytest.raises(InvalidCredentials):
            await s.auth.authenticate(email=email, password=PASSWORD)
        [entry] = await s.audit_entries(audit.PASSWORD_RESET)
        assert new_password not in json.dumps([entry.before, entry.after])


async def test_reset_with_policy_violating_password_keeps_credential_and_token(
    db: AsyncSession,
) -> None:
    s = build_services(db)
    await _active_account(s, "weak@hasoub.org")
    await s.auth.request_password_reset("weak@hasoub.org")
    token = s.notifier.last_reset("weak@hasoub.org")
    with pytest.raises(ValidationFailed) as caught:
        await s.auth.reset_password(token=token, new_password="short")
    assert caught.value.field == "password"
    await s.auth.authenticate(email="weak@hasoub.org", password=PASSWORD)
    # The token was not consumed by the rejected attempt.
    await s.auth.reset_password(token=token, new_password="a long enough password")
