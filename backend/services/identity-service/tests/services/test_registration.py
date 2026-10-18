import json

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.models.account import Account
from app.models.enums import AccountState, Role
from app.schemas.auth import RegisterRequest
from app.services import audit
from app.services.errors import Conflict, Forbidden, InvalidToken, ValidationFailed
from app.services.passwords import check_password_policy
from tests.conftest import rollback_session
from tests.fakes import build_services, make_settings
from tests.strategies import (
    case_variant,
    db_property,
    emails,
    self_registration_roles,
    valid_passwords,
)

PASSWORD = "correct horse battery staple"
ROLE_VALUES = {"HL_Admin", "Candidate", "Referrer"}


def _error_fields(exc: ValidationError) -> set[str]:
    return {str(error["loc"][-1]) for error in exc.errors()}


# Feature: auth-and-roles, Property 3: Role values outside the three are always rejected
@settings(max_examples=100)
@given(role=st.one_of(st.text(), st.integers(), st.none()).filter(lambda r: r not in ROLE_VALUES))
def test_unknown_or_missing_role_is_rejected_naming_role(role: object) -> None:
    payload: dict[str, object] = {"email": "someone@hasoub.org", "password": PASSWORD}
    if role is not None:
        payload["role"] = role
    with pytest.raises(ValidationError) as caught:
        RegisterRequest.model_validate(payload)
    assert _error_fields(caught.value) == {"role"}


# Feature: auth-and-roles, Property 4: Invalid emails and non-compliant passwords are
# rejected with the offending field
@settings(max_examples=100)
@given(
    email=st.one_of(
        st.just(""),
        st.text(alphabet=st.characters(blacklist_characters="@"), max_size=40),
        st.builds(lambda n: "a" * n + "@hasoub.org", st.integers(244, 400)),
        st.builds(lambda s: f"{s}@", st.text(min_size=1, max_size=10)),
    )
)
def test_invalid_email_is_rejected_naming_email(email: str) -> None:
    with pytest.raises(ValidationError) as caught:
        RegisterRequest.model_validate({"email": email, "password": PASSWORD, "role": "Candidate"})
    assert _error_fields(caught.value) == {"email"}


# Feature: auth-and-roles, Property 4: Invalid emails and non-compliant passwords are
# rejected with the offending field
@settings(max_examples=100)
@given(password=st.text(max_size=11) | st.text(alphabet=" \t\n", min_size=12, max_size=20))
def test_non_compliant_password_is_rejected_naming_password(password: str) -> None:
    with pytest.raises(ValidationFailed) as caught:
        check_password_policy(password, make_settings(auth_password_min_length=12))
    assert caught.value.field == "password"


@settings(max_examples=100)
@given(password=valid_passwords)
def test_compliant_password_passes_policy(password: str) -> None:
    check_password_policy(password, make_settings(auth_password_min_length=12))


pytestmark_db = pytest.mark.integration


# Feature: auth-and-roles, Property 1: Registration creates exactly one Unverified
# account with the requested role
@pytestmark_db
@db_property
@given(email=emails, password=valid_passwords, role=self_registration_roles)
async def test_registration_creates_one_unverified_account(
    db_engine: AsyncEngine, email: str, password: str, role: Role
) -> None:
    async with rollback_session(db_engine) as db:
        s = build_services(db)
        account = await s.auth.register(email=email, password=password, role=role)
        count = await db.scalar(select(func.count()).select_from(Account))
        assert count == 1
        assert account.role is role
        assert account.account_state is AccountState.UNVERIFIED
        # Property 5 (persistence half): only a non-reversible hash is stored.
        assert account.hashed_password != password
        assert s.provider.verify_password(password, account.hashed_password)
        [entry] = await s.audit_entries(audit.ACCOUNT_CREATED)
        assert entry.actor_account_id == account.id == entry.target_account_id
        assert password not in json.dumps([entry.before, entry.after])
        assert s.notifier.last_verification(email)


# Feature: auth-and-roles, Property 2: Case-insensitive email uniqueness
@pytestmark_db
@db_property
@given(email=emails, flips=st.lists(st.booleans(), min_size=1, max_size=8))
async def test_email_uniqueness_is_case_insensitive(
    db_engine: AsyncEngine, email: str, flips: list[bool]
) -> None:
    async with rollback_session(db_engine) as db:
        s = build_services(db)
        await s.auth.register(email=email, password=PASSWORD, role=Role.CANDIDATE)
        with pytest.raises(Conflict):
            await s.auth.register(
                email=case_variant(email, flips), password=PASSWORD, role=Role.REFERRER
            )
        assert await db.scalar(select(func.count()).select_from(Account)) == 1


@pytestmark_db
async def test_registering_as_hl_admin_is_forbidden_and_non_disclosing(db: AsyncSession) -> None:
    s = build_services(db)
    await s.auth.register(email="taken@hasoub.org", password=PASSWORD, role=Role.CANDIDATE)
    outcomes = []
    for email in ("taken@hasoub.org", "free@hasoub.org"):
        with pytest.raises(Forbidden) as caught:
            await s.auth.register(email=email, password=PASSWORD, role=Role.HL_ADMIN)
        outcomes.append((type(caught.value), caught.value.code, caught.value.message))
    assert outcomes[0] == outcomes[1]
    assert await db.scalar(select(func.count()).select_from(Account)) == 1


@pytestmark_db
async def test_registration_rejects_policy_violating_password(db: AsyncSession) -> None:
    s = build_services(db)
    with pytest.raises(ValidationFailed) as caught:
        await s.auth.register(email="short@hasoub.org", password="short", role=Role.CANDIDATE)
    assert caught.value.field == "password"
    assert await db.scalar(select(func.count()).select_from(Account)) == 0


# Feature: auth-and-roles, Property 8: Verification transitions Unverified to Active
# only while valid
@pytestmark_db
@db_property
@given(
    email=emails,
    presentation=st.sampled_from(["valid", "expired", "unknown", "consumed"]),
)
async def test_verification_activates_only_with_a_valid_token(
    db_engine: AsyncEngine, email: str, presentation: str
) -> None:
    async with rollback_session(db_engine) as db:
        s = build_services(db)
        account = await s.auth.register(email=email, password=PASSWORD, role=Role.CANDIDATE)
        token = s.notifier.last_verification(email)
        if presentation == "valid":
            await s.auth.verify_email(token)
            assert account.account_state is AccountState.ACTIVE
            [entry] = await s.audit_entries(audit.ACCOUNT_VERIFIED)
            assert entry.actor_account_id == account.id
            assert entry.before == {"account_state": "Unverified"}
            assert entry.after == {"account_state": "Active"}
            return
        if presentation == "expired":
            s.clock.advance(s.settings.auth_verification_token_ttl_seconds + 1)
        elif presentation == "unknown":
            token = token[::-1] + "z"
        else:
            await s.auth.resend_verification(email)  # supersedes, i.e. consumes, the token
        with pytest.raises(InvalidToken):
            await s.auth.verify_email(token)
        assert account.account_state is AccountState.UNVERIFIED
        assert await s.audit_entries(audit.ACCOUNT_VERIFIED) == []
