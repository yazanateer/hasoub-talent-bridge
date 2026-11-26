"""The Google sign-in tables, the attempt store and migration 0006 (google-sign-in task 2.3).

Database tests run inside one rolled-back transaction (``db`` fixture) and are
skipped without ``DATABASE_URL``; CI runs them against a migrated database. The
migration is also checked offline, as rendered SQL, so it is covered without a
database too.
"""

import os
import subprocess
import sys
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.account import Account
from app.models.enums import AccountState, Role
from app.models.google_attempt import GoogleAttempt
from app.models.linked_identity import GOOGLE, LinkedIdentity
from app.services.auth_provider.google import GoogleIdentity, code_challenge
from app.services.demo_purge import SPEC, load_metadata, purge
from app.services.errors import GoogleSignInFailed
from app.services.google.attempts import GoogleAttemptStore
from app.services.tokens import hash_token
from tests.conftest import requires_db
from tests.fakes import make_settings

SERVICE_DIR = Path(__file__).resolve().parents[2]
DUMMY_DATABASE_URL = "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy"
START = datetime(2026, 11, 27, 9, 0, tzinfo=UTC)
PERSON = GoogleIdentity(subject="g-1", email="lina@example.org", email_verified=True, name="Lina")


class Clock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now


def _store(
    db: AsyncSession | None, clock: Callable[[], datetime] = lambda: START
) -> GoogleAttemptStore:
    return GoogleAttemptStore(cast(AsyncSession, db), make_settings(), clock=clock)


async def _account(db: AsyncSession, email: str, role: Role = Role.CANDIDATE) -> Account:
    account = Account(
        id=uuid.uuid4(),
        email=email,
        email_normalized=email.lower(),
        hashed_password="!",
        role=role,
        account_state=AccountState.ACTIVE,
    )
    db.add(account)
    await db.flush()
    return account


async def _count(db: AsyncSession, model: Any, *where: Any) -> int:
    return int(
        (await db.execute(select(func.count()).select_from(model).where(*where))).scalar_one()
    )


# --- invalid starts need no database ---------------------------------------------


@pytest.mark.parametrize(
    "kwargs",
    [
        {"intent": "sign_up"},
        {"intent": "sign_up", "role": Role.HL_ADMIN},
        {"intent": "sign_in", "role": Role.CANDIDATE},
        {"intent": "link"},
        {"intent": "sign_in", "account_id": uuid.uuid4()},
    ],
    ids=[
        "sign-up-without-role",
        "sign-up-as-admin",
        "sign-in-with-role",
        "link-without-account",
        "sign-in-with-account",
    ],
)
async def test_an_invalid_start_is_refused_before_anything_is_stored(
    kwargs: dict[str, Any],
) -> None:
    with pytest.raises(ValueError):
        await _store(None).start(**kwargs)


# --- the store --------------------------------------------------------------------


@pytest.mark.integration
@requires_db
async def test_start_stores_only_hashes_of_the_browser_secrets(db: AsyncSession) -> None:
    started = await _store(db).start(intent="sign_up", role=Role.REFERRER, return_to="/home")

    row = await db.get(GoogleAttempt, started.attempt_id)
    assert row is not None
    assert row.state_hash == hash_token(started.state) != started.state
    assert row.binding_hash == hash_token(started.binding) != started.binding
    assert started.state not in repr(vars(row)) and started.binding not in repr(vars(row))
    assert row.nonce == started.nonce
    assert row.code_verifier is not None
    assert code_challenge(row.code_verifier) == started.code_challenge
    assert 43 <= len(row.code_verifier) <= 128
    assert row.role is Role.REFERRER and row.intent == "sign_up"
    assert row.expires_at == START + timedelta(seconds=600) == started.expires_at
    assert row.used_at is None


@pytest.mark.integration
@requires_db
async def test_a_callback_from_the_same_browser_is_claimed_once(db: AsyncSession) -> None:
    store = _store(db)
    started = await store.start(intent="sign_in")

    claimed = await store.claim(state=started.state, binding=started.binding)

    assert claimed.id == started.attempt_id
    assert claimed.used_at == START
    with pytest.raises(GoogleSignInFailed) as replay:
        await store.claim(state=started.state, binding=started.binding)
    assert replay.value.reason == "replayed"


@pytest.mark.integration
@requires_db
@pytest.mark.parametrize("binding", ["someone-elses-cookie", None, ""])
async def test_a_callback_from_another_browser_is_refused(
    db: AsyncSession, binding: str | None
) -> None:
    store = _store(db)
    started = await store.start(intent="sign_in")

    with pytest.raises(GoogleSignInFailed) as refused:
        await store.claim(state=started.state, binding=binding)

    assert refused.value.reason == "other_browser"
    row = await db.get(GoogleAttempt, started.attempt_id)
    assert row is not None and row.used_at is None


@pytest.mark.integration
@requires_db
async def test_an_unknown_state_is_refused(db: AsyncSession) -> None:
    started = await _store(db).start(intent="sign_in")

    with pytest.raises(GoogleSignInFailed) as refused:
        await _store(db).claim(state="not-the-state", binding=started.binding)

    assert refused.value.reason == "unknown_attempt"


@pytest.mark.integration
@requires_db
async def test_a_late_callback_is_refused(db: AsyncSession) -> None:
    clock = Clock()
    store = _store(db, clock)
    in_time, late = await store.start(intent="sign_in"), await store.start(intent="sign_in")
    clock.now = START + timedelta(seconds=599)

    await store.claim(state=in_time.state, binding=in_time.binding)
    clock.now = START + timedelta(seconds=600)
    with pytest.raises(GoogleSignInFailed) as refused:
        await store.claim(state=late.state, binding=late.binding)

    assert refused.value.reason == "expired"


@pytest.mark.integration
@requires_db
async def test_finish_forgets_the_nonce_and_the_verifier(db: AsyncSession) -> None:
    store = _store(db)
    started = await store.start(intent="sign_in")
    claimed = await store.claim(state=started.state, binding=started.binding)

    await store.finish(claimed)

    row = await db.get(GoogleAttempt, started.attempt_id)
    assert row is not None and row.nonce is None and row.code_verifier is None


@pytest.mark.integration
@requires_db
async def test_a_ticket_hands_the_identity_back_once(db: AsyncSession) -> None:
    store = _store(db)
    started = await store.start(intent="sign_in", return_to="/jobs")
    claimed = await store.claim(state=started.state, binding=started.binding)

    ticket = await store.issue_ticket(claimed, PERSON)
    assert claimed.ticket_hash == hash_token(ticket)
    pending = await store.redeem_ticket(ticket)

    assert pending.identity == PERSON
    assert pending.return_to == "/jobs"
    row = await db.get(GoogleAttempt, started.attempt_id)
    assert row is not None
    assert (row.ticket_hash, row.pending_subject, row.pending_email, row.pending_name) == (
        None,
        None,
        None,
        None,
    )
    with pytest.raises(GoogleSignInFailed):
        await store.redeem_ticket(ticket)


@pytest.mark.integration
@requires_db
async def test_a_ticket_is_only_for_a_verified_email_and_expires(db: AsyncSession) -> None:
    clock = Clock()
    store = _store(db, clock)
    started = await store.start(intent="sign_in")
    claimed = await store.claim(state=started.state, binding=started.binding)
    unverified = GoogleIdentity(subject="g-2", email="x@example.org", email_verified=False)

    with pytest.raises(ValueError):
        await store.issue_ticket(claimed, unverified)
    ticket = await store.issue_ticket(claimed, PERSON)
    clock.now = START + timedelta(minutes=10)
    with pytest.raises(GoogleSignInFailed) as refused:
        await store.redeem_ticket(ticket)

    assert refused.value.reason == "expired"


@pytest.mark.integration
@requires_db
async def test_a_new_start_deletes_attempts_older_than_an_hour(db: AsyncSession) -> None:
    clock = Clock()
    store = _store(db, clock)
    old = await store.start(intent="sign_in")
    clock.now = START + timedelta(minutes=30)
    recent = await store.start(intent="sign_in")
    clock.now = START + timedelta(minutes=61)

    newest = await store.start(intent="sign_in")

    ids = set((await db.execute(select(GoogleAttempt.id))).scalars())
    assert old.attempt_id not in ids
    assert {recent.attempt_id, newest.attempt_id} <= ids


# --- the tables -------------------------------------------------------------------


@pytest.mark.integration
@requires_db
async def test_deleting_an_account_deletes_its_google_link_and_attempts(db: AsyncSession) -> None:
    account = await _account(db, "cascade@example.org")
    db.add(LinkedIdentity(account_id=account.id, provider=GOOGLE, subject="g-cascade"))
    started = await _store(db).start(intent="link", account_id=account.id)

    await db.delete(account)
    await db.flush()
    db.expunge_all()

    assert await _count(db, LinkedIdentity, LinkedIdentity.subject == "g-cascade") == 0
    assert await _count(db, GoogleAttempt, GoogleAttempt.id == started.attempt_id) == 0


@pytest.mark.integration
@requires_db
async def test_a_google_account_links_to_one_account_and_back(db: AsyncSession) -> None:
    first = await _account(db, "first@example.org")
    second = await _account(db, "second@example.org")
    db.add(LinkedIdentity(account_id=first.id, provider=GOOGLE, subject="g-unique"))
    await db.flush()

    for duplicate in (
        LinkedIdentity(account_id=second.id, provider=GOOGLE, subject="g-unique"),
        LinkedIdentity(account_id=first.id, provider=GOOGLE, subject="g-other"),
    ):
        with pytest.raises(IntegrityError):
            async with db.begin_nested():
                db.add(duplicate)
                await db.flush()


@pytest.mark.integration
@requires_db
async def test_the_tables_refuse_an_admin_role_and_an_unknown_provider(db: AsyncSession) -> None:
    account = await _account(db, "checks@example.org")
    admin_attempt = GoogleAttempt(
        state_hash="a" * 64,
        binding_hash="b" * 64,
        intent="sign_up",
        role=Role.HL_ADMIN,
        expires_at=START,
    )
    for row in (
        admin_attempt,
        LinkedIdentity(account_id=account.id, provider="facebook", subject="f-1"),
    ):
        with pytest.raises(IntegrityError):
            async with db.begin_nested():
                db.add(row)
                await db.flush()


@pytest.mark.integration
@requires_db
async def test_demo_purge_removes_google_rows_of_demo_accounts_only(db: AsyncSession) -> None:
    store = _store(db)
    demo = await _account(db, "demo.candidate.99@example.org")
    real = await _account(db, "someone.real@example.com")
    db.add(LinkedIdentity(account_id=demo.id, provider=GOOGLE, subject="g-demo"))
    db.add(LinkedIdentity(account_id=real.id, provider=GOOGLE, subject="g-real"))
    await store.start(intent="link", account_id=demo.id)
    waiting = await store.start(intent="sign_in")
    claimed = await store.claim(state=waiting.state, binding=waiting.binding)
    await store.issue_ticket(
        claimed,
        GoogleIdentity(subject="g-new", email="demo.referrer.99@example.org", email_verified=True),
    )
    await db.flush()

    await purge(db, load_metadata(), SPEC, {})
    db.expunge_all()

    assert await _count(db, LinkedIdentity, LinkedIdentity.subject == "g-demo") == 0
    assert await _count(db, LinkedIdentity, LinkedIdentity.subject == "g-real") == 1
    assert await _count(db, GoogleAttempt, GoogleAttempt.account_id == demo.id) == 0
    assert await _count(db, GoogleAttempt, GoogleAttempt.id == claimed.id) == 0


@pytest.mark.integration
@requires_db
async def test_a_migrated_database_is_at_the_google_revision(db: AsyncSession) -> None:
    exists = (await db.execute(text("SELECT to_regclass('alembic_version')"))).scalar()
    if exists is None:
        pytest.skip("database created from the models, not migrated")
    version = (await db.execute(text("SELECT version_num FROM alembic_version"))).scalar()

    assert version == "0006_google_sign_in"


# --- migration 0006, rendered offline --------------------------------------------


def _alembic_sql(*args: str) -> str:
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *args, "--sql"],
        cwd=SERVICE_DIR,
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "DATABASE_URL": DUMMY_DATABASE_URL},
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_migration_0006_creates_both_tables_and_reuses_the_role_type() -> None:
    sql = _alembic_sql("upgrade", "0005_referrer_profile:0006_google_sign_in")

    assert "CREATE TABLE linked_identity" in sql
    assert "CREATE TABLE google_attempt" in sql
    assert "ON DELETE CASCADE" in sql
    assert "CREATE TYPE" not in sql


def test_migration_0006_downgrade_drops_both_tables_and_keeps_the_role_type() -> None:
    sql = _alembic_sql("downgrade", "0006_google_sign_in:0005_referrer_profile")

    assert "DROP TABLE google_attempt" in sql
    assert "DROP TABLE linked_identity" in sql
    assert "DROP TYPE" not in sql
