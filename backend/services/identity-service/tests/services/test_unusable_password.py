"""Accounts without a usable password (google-sign-in task 3.1).

An Account created with Google, or whose earlier password was invalidated, stores
the unusable marker. Password sign-in refuses it exactly like a wrong password,
after the same hash work (4.1); the existing reset gives it a password (4.2).
"""

import uuid
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.account import UNUSABLE_PASSWORD, Account
from app.models.enums import AccountState, Role
from app.services import audit
from app.services.errors import InvalidCredentials, ServiceError
from tests.conftest import requires_db
from tests.fakes import Services, build_services, make_provider

PASSWORD = "correct horse battery staple"
NEW_PASSWORD = "a brand new passphrase 2026"


def _account(hashed: str) -> Account:
    return Account(
        id=uuid.uuid4(),
        email="x@example.org",
        email_normalized="x@example.org",
        hashed_password=hashed,
        role=Role.CANDIDATE,
        account_state=AccountState.ACTIVE,
    )


def _shape(exc: ServiceError) -> tuple[type, str, str, str | None]:
    return (type(exc), exc.code, exc.message, exc.field)


def test_the_marker_means_no_password() -> None:
    provider = make_provider()

    assert _account(UNUSABLE_PASSWORD).has_password is False
    assert _account(provider.hash_password(PASSWORD)).has_password is True


@pytest.mark.parametrize("attempt", [PASSWORD, UNUSABLE_PASSWORD, "", "!!"])
def test_no_password_matches_the_marker(attempt: str) -> None:
    assert make_provider().verify_password(attempt, UNUSABLE_PASSWORD) is False


async def _google_only(s: Services, email: str) -> Account:
    """An Active Account as Google sign-in will leave it: no usable password."""
    account = await s.auth.register(email=email, password=PASSWORD, role=Role.CANDIDATE)
    await s.auth.verify_email(s.notifier.last_verification(email))
    account.hashed_password = UNUSABLE_PASSWORD
    await s.db.flush()
    return account


@pytest.mark.integration
@requires_db
@pytest.mark.parametrize("attempt", [PASSWORD, UNUSABLE_PASSWORD, "anything at all 123"])
async def test_password_sign_in_is_refused_like_a_wrong_password(
    db: AsyncSession, attempt: str
) -> None:
    s = build_services(db)
    await _google_only(s, "google.only@example.org")
    await s.auth.register(email="has.password@example.org", password=PASSWORD, role=Role.CANDIDATE)
    await s.auth.verify_email(s.notifier.last_verification("has.password@example.org"))

    with pytest.raises(InvalidCredentials) as google_only:
        await s.auth.authenticate(email="google.only@example.org", password=attempt)
    with pytest.raises(InvalidCredentials) as wrong_password:
        await s.auth.authenticate(email="has.password@example.org", password="not the password 1")

    assert _shape(google_only.value) == _shape(wrong_password.value)
    reasons = [
        entry.after["reason"] for entry in await s.audit_entries(audit.LOGIN_FAILED) if entry.after
    ]
    assert reasons == ["invalid_credentials", "invalid_credentials"]


@pytest.mark.integration
@requires_db
async def test_the_refusal_spends_a_real_hash_check(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = build_services(db)
    await _google_only(s, "timing@example.org")
    checked: list[str] = []
    verify = s.provider.verify_password

    def recording(plaintext: str, hashed: str) -> Any:
        checked.append(hashed)
        return verify(plaintext, hashed)

    monkeypatch.setattr(s.provider, "verify_password", recording)

    with pytest.raises(InvalidCredentials):
        await s.auth.authenticate(email="timing@example.org", password=PASSWORD)

    # One check against a real bcrypt hash, never a shortcut on the marker.
    assert len(checked) == 1
    assert checked[0] != UNUSABLE_PASSWORD and checked[0].startswith("$bcrypt-sha256$")


@pytest.mark.integration
@requires_db
async def test_a_password_reset_adds_a_password(db: AsyncSession) -> None:
    s = build_services(db)
    account = await _google_only(s, "adds.password@example.org")

    await s.auth.request_password_reset("adds.password@example.org")
    await s.auth.reset_password(
        token=s.notifier.last_reset("adds.password@example.org"), new_password=NEW_PASSWORD
    )
    session = await s.auth.authenticate(email="adds.password@example.org", password=NEW_PASSWORD)

    assert session.account.id == account.id
    assert account.has_password is True
