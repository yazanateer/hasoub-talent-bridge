import uuid

import pytest
from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.models.enums import AccountState, Role
from app.services.errors import InvalidRefreshToken, InvalidToken
from app.services.session import Session
from tests.conftest import rollback_session
from tests.fakes import Services, build_services
from tests.strategies import db_property, emails

pytestmark = pytest.mark.integration

PASSWORD = "correct horse battery staple"
NEW_PASSWORD = "a brand new password"
ADMIN = Session(account_id=uuid.uuid4(), role=Role.HL_ADMIN)


async def _active_account(s: Services, email: str) -> None:
    await s.auth.register(email=email, password=PASSWORD, role=Role.CANDIDATE)
    await s.auth.verify_email(s.notifier.last_verification(email))


# Feature: auth-and-roles, Property 7: Single-use and superseded tokens cannot be reused
@db_property
@given(email=emails, resends=st.integers(1, 3))
async def test_verification_tokens_are_single_use_and_superseded(
    db_engine: AsyncEngine, email: str, resends: int
) -> None:
    async with rollback_session(db_engine) as db:
        s = build_services(db)
        await s.auth.register(email=email, password=PASSWORD, role=Role.CANDIDATE)
        for _ in range(resends):
            await s.auth.resend_verification(email)
        *superseded, current = s.notifier.verification[email]
        for token in superseded:
            with pytest.raises(InvalidToken):
                await s.auth.verify_email(token)
        account = await s.account(email)
        assert account is not None
        assert account.account_state is AccountState.UNVERIFIED
        await s.auth.verify_email(current)
        with pytest.raises(InvalidToken):
            await s.auth.verify_email(current)


# Feature: auth-and-roles, Property 7: Single-use and superseded tokens cannot be reused
@db_property
@given(email=emails, requests=st.integers(1, 3))
async def test_reset_tokens_are_single_use_and_superseded(
    db_engine: AsyncEngine, email: str, requests: int
) -> None:
    async with rollback_session(db_engine) as db:
        s = build_services(db)
        await _active_account(s, email)
        for _ in range(requests + 1):
            await s.auth.request_password_reset(email)
        *superseded, current = s.notifier.reset[email]
        account = await s.account(email)
        assert account is not None
        stored = account.hashed_password
        for token in superseded:
            with pytest.raises(InvalidToken):
                await s.auth.reset_password(token=token, new_password=NEW_PASSWORD)
        assert account.hashed_password == stored
        await s.auth.reset_password(token=current, new_password=NEW_PASSWORD)
        changed = account.hashed_password
        with pytest.raises(InvalidToken):
            await s.auth.reset_password(token=current, new_password="yet another password")
        assert account.hashed_password == changed


async def test_expired_verification_and_reset_tokens_are_rejected(db: AsyncSession) -> None:
    s = build_services(db)
    email = "late@hasoub.org"
    await s.auth.register(email=email, password=PASSWORD, role=Role.CANDIDATE)
    s.clock.advance(s.settings.auth_verification_token_ttl_seconds)
    with pytest.raises(InvalidToken):
        await s.auth.verify_email(s.notifier.last_verification(email))
    account = await s.account(email)
    assert account is not None
    assert account.account_state is AccountState.UNVERIFIED

    await s.auth.resend_verification(email)
    await s.auth.verify_email(s.notifier.last_verification(email))
    await s.auth.request_password_reset(email)
    s.clock.advance(s.settings.auth_reset_token_ttl_seconds)
    stored = account.hashed_password
    with pytest.raises(InvalidToken):
        await s.auth.reset_password(token=s.notifier.last_reset(email), new_password=NEW_PASSWORD)
    assert account.hashed_password == stored


# Feature: auth-and-roles, Property 11: Refresh round-trip issues new access tokens
# until revoked
@db_property
@given(
    email=emails,
    refreshes=st.integers(1, 3),
    ending=st.sampled_from(["logout", "reset", "expiry", "unknown", "disabled"]),
)
async def test_refresh_round_trip_until_revoked(
    db_engine: AsyncEngine, email: str, refreshes: int, ending: str
) -> None:
    async with rollback_session(db_engine) as db:
        s = build_services(db)
        await _active_account(s, email)
        session = await s.auth.authenticate(email=email, password=PASSWORD)
        assert session.refresh_token is not None
        refresh_token = session.refresh_token
        for _ in range(refreshes):
            renewed = await s.auth.refresh(refresh_token=refresh_token)
            claims = s.provider.verify_access_token(renewed.access_token)
            assert claims.sub == str(session.account.id)
            assert renewed.refresh_token is not None
            # Rotation spends the presented refresh token.
            with pytest.raises(InvalidRefreshToken):
                await s.auth.refresh(refresh_token=refresh_token)
            refresh_token = renewed.refresh_token

        if ending == "logout":
            await s.auth.logout(refresh_token=refresh_token)
        elif ending == "reset":
            await s.auth.request_password_reset(email)
            await s.auth.reset_password(
                token=s.notifier.last_reset(email), new_password=NEW_PASSWORD
            )
        elif ending == "expiry":
            s.clock.advance(s.settings.auth_refresh_token_ttl_seconds)
        elif ending == "unknown":
            refresh_token += "x"
        else:
            await s.accounts.set_account_state(
                actor=ADMIN, target=session.account.id, state=AccountState.DISABLED
            )
        with pytest.raises(InvalidRefreshToken):
            await s.auth.refresh(refresh_token=refresh_token)


async def test_no_refresh_token_when_disabled_by_configuration(db: AsyncSession) -> None:
    s = build_services(db, auth_refresh_token_enabled=False)
    await _active_account(s, "norefresh@hasoub.org")
    session = await s.auth.authenticate(email="norefresh@hasoub.org", password=PASSWORD)
    assert session.refresh_token is None


async def test_tokens_are_stored_only_as_hashes(db: AsyncSession) -> None:
    from sqlalchemy import select

    from app.models.refresh_token import RefreshToken
    from app.models.verification_token import VerificationToken

    s = build_services(db)
    await _active_account(s, "hashes@hasoub.org")
    session = await s.auth.authenticate(email="hashes@hasoub.org", password=PASSWORD)
    stored = [*(await db.scalars(select(RefreshToken.token_hash))).all()]
    stored += (await db.scalars(select(VerificationToken.token_hash))).all()
    assert session.refresh_token not in stored
    assert s.notifier.last_verification("hashes@hasoub.org") not in stored
