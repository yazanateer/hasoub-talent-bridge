"""Which Account a sign-in with Google reaches (google-sign-in task 3.4).

The decision table of the design's Testing Strategy, item 3, and a property over
random sequences of sign-ins: no HL_Admin Account is ever created through Google
and there is at most one Account per email (3.4, 10.2). Every test runs inside one
rolled-back transaction with the fake provider; no network, no Google account.
"""

import uuid
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.models.account import UNUSABLE_PASSWORD, Account
from app.models.audit_log import AuditLog
from app.models.enums import AccountState, Role
from app.models.linked_identity import LinkedIdentity
from app.models.refresh_token import RefreshToken
from app.services import audit
from app.services.auth_provider.google import GoogleIdentity
from app.services.auth_provider.google_fake import FakeGoogleProvider
from app.services.errors import (
    Forbidden,
    GoogleLinkRequired,
    GoogleSignInFailed,
    InvalidCredentials,
    PasswordRequired,
)
from app.services.google.sign_in import ChooseRole, GoogleSignInService, Linked, Outcome, SignedIn
from tests.conftest import requires_db, rollback_session
from tests.fakes import Services, build_services
from tests.strategies import db_property

pytestmark = pytest.mark.integration

PASSWORD = "correct horse battery staple"


def person(
    subject: str, email: str, *, verified: bool = True, name: str | None = "N"
) -> GoogleIdentity:
    return GoogleIdentity(subject=subject, email=email, email_verified=verified, name=name)


@dataclass
class World:
    s: Services
    google: GoogleSignInService
    fake: FakeGoogleProvider

    async def sign(
        self,
        intent: Any,
        identity: GoogleIdentity,
        *,
        role: Role | None = None,
        account_id: uuid.UUID | None = None,
    ) -> Outcome:
        started = await self.google.start(intent=intent, role=role, account_id=account_id)
        query = parse_qs(urlsplit(started.authorization_url).query)
        code = self.fake.mint_code(
            identity,
            nonce=query["nonce"][0],
            code_challenge=query["code_challenge"][0],
            redirect_uri=query["redirect_uri"][0],
        )
        return await self.google.complete(
            state=started.attempt.state, binding=started.attempt.binding, code=code
        )

    async def password_account(
        self, email: str, role: Role = Role.CANDIDATE, *, verified: bool = True
    ) -> Account:
        account = await self.s.auth.register(email=email, password=PASSWORD, role=role)
        if verified:
            await self.s.auth.verify_email(self.s.notifier.last_verification(email))
        return account

    async def count(self, model: Any, *where: Any) -> int:
        statement = select(func.count()).select_from(model).where(*where)
        return int((await self.s.db.execute(statement)).scalar_one())


def make_world(db: AsyncSession, **settings: object) -> World:
    s = build_services(db, **settings)
    fake = FakeGoogleProvider(secret="test", authorize_url="http://x/fake", clock=s.clock)
    google = GoogleSignInService(db, s.settings, fake, s.provider, s.notifier, s.clock)
    return World(s=s, google=google, fake=fake)


@pytest.fixture
def world(db: AsyncSession) -> World:
    return make_world(db)


def _signed_in(outcome: Outcome) -> SignedIn:
    assert isinstance(outcome, SignedIn), outcome
    return outcome


async def _reasons(db: AsyncSession) -> list[str]:
    rows: list[dict[str, Any] | None] = list(
        (
            await db.execute(select(AuditLog.after).where(AuditLog.action == audit.LOGIN_FAILED))
        ).scalars()
    )
    return [after["reason"] for after in rows if after and after.get("method") == "google"]


# --- new Accounts (3.1 to 3.9) ----------------------------------------------------


@requires_db
@pytest.mark.parametrize("role", [Role.CANDIDATE, Role.REFERRER])
async def test_sign_up_creates_an_active_account_of_the_chosen_role(
    world: World, role: Role
) -> None:
    signed = _signed_in(await world.sign("sign_up", person("g-1", "New@Example.org"), role=role))

    account = signed.session.account
    assert signed.new_account is True
    assert (account.role, account.account_state) == (role, AccountState.ACTIVE)
    assert account.email_normalized == "new@example.org"
    assert account.hashed_password == UNUSABLE_PASSWORD
    assert signed.name == "N"
    assert await world.count(LinkedIdentity, LinkedIdentity.account_id == account.id) == 1
    claims = world.s.provider.verify_access_token(signed.session.access_token)
    assert (claims.sub, claims.role) == (str(account.id), role)
    assert signed.session.refresh_token is not None
    [created] = await world.s.audit_entries(audit.ACCOUNT_CREATED)
    assert created.after == {"role": role.value, "account_state": "Active", "method": "google"}
    assert world.s.notifier.sign_in_method_added == []  # a new Account gets no notice


@requires_db
async def test_sign_in_without_an_account_asks_for_the_role_first(world: World) -> None:
    outcome = await world.sign("sign_in", person("g-2", "fresh@example.org", name="Fresh"))

    assert isinstance(outcome, ChooseRole) and outcome.name == "Fresh"
    assert await world.count(Account) == 0
    with pytest.raises(Forbidden):
        await world.google.choose_role(ticket=outcome.ticket, role=Role.HL_ADMIN)
    signed = await world.google.choose_role(ticket=outcome.ticket, role=Role.REFERRER)
    assert signed.session.account.role is Role.REFERRER and signed.new_account
    with pytest.raises(GoogleSignInFailed):
        await world.google.choose_role(ticket=outcome.ticket, role=Role.REFERRER)


@requires_db
async def test_a_role_choice_is_refused_if_the_email_was_taken_meanwhile(world: World) -> None:
    outcome = await world.sign("sign_in", person("g-3", "race@example.org"))
    assert isinstance(outcome, ChooseRole)
    await world.password_account("race@example.org")

    with pytest.raises(GoogleSignInFailed):
        await world.google.choose_role(ticket=outcome.ticket, role=Role.CANDIDATE)
    assert await world.count(Account, Account.email_normalized == "race@example.org") == 1


@requires_db
async def test_no_admin_is_ever_created_through_google(world: World) -> None:
    with pytest.raises(Forbidden):
        await world.google.start(intent="sign_up", role=Role.HL_ADMIN)
    with pytest.raises(ValueError):
        await world.google.start(intent="sign_in", role=Role.HL_ADMIN)

    assert await world.count(Account, Account.role == Role.HL_ADMIN) == 0


# --- existing Accounts (2.1 to 2.9) -----------------------------------------------


@requires_db
async def test_a_linked_google_account_reaches_its_account(world: World) -> None:
    first = _signed_in(
        await world.sign("sign_up", person("g-4", "lina@example.org"), role=Role.CANDIDATE)
    )

    # Google now reports another email for the same account id: the id decides.
    again = _signed_in(await world.sign("sign_in", person("g-4", "lina.new@example.org")))

    assert again.session.account.id == first.session.account.id
    assert again.new_account is False


@requires_db
async def test_an_active_account_with_the_same_email_is_linked_and_told(world: World) -> None:
    account = await world.password_account("rami@example.org", Role.REFERRER)

    signed = _signed_in(await world.sign("sign_in", person("g-5", "Rami@Example.org")))

    assert signed.session.account.id == account.id
    assert signed.session.account.role is Role.REFERRER  # never from Google
    assert [email for email, _ in world.s.notifier.sign_in_method_added] == ["rami@example.org"]
    await world.s.auth.authenticate(email="rami@example.org", password=PASSWORD)  # still works
    assert [entry.after for entry in await world.s.audit_entries(audit.GOOGLE_LINKED)] == [
        {"method": "google"}
    ]


@requires_db
async def test_an_unverified_account_is_activated_and_its_password_invalidated(
    world: World,
) -> None:
    account = await world.password_account("taken@example.org", verified=False)

    signed = _signed_in(await world.sign("sign_in", person("g-6", "taken@example.org")))

    assert signed.session.account.id == account.id
    assert account.account_state is AccountState.ACTIVE
    assert account.has_password is False
    with pytest.raises(InvalidCredentials):
        await world.s.auth.authenticate(email="taken@example.org", password=PASSWORD)
    google_entries = [
        e.action for e in await world.s.audit_entries() if e.after and e.after.get("method")
    ]
    # The test clock is frozen, so the three entries share a timestamp: compare as a set.
    assert sorted(google_entries) == sorted(
        [audit.ACCOUNT_VERIFIED, audit.PASSWORD_INVALIDATED, audit.GOOGLE_LINKED]
    )


@requires_db
async def test_activation_revokes_sessions_opened_before_it(world: World) -> None:
    account = await world.password_account("old.session@example.org")
    session = await world.s.auth.authenticate(email="old.session@example.org", password=PASSWORD)
    account.account_state = AccountState.UNVERIFIED
    await world.s.db.flush()

    await world.sign("sign_in", person("g-7", "old.session@example.org"))

    open_tokens = await world.count(
        RefreshToken,
        RefreshToken.account_id == account.id,
        RefreshToken.revoked_at.is_(None),
    )
    assert session.refresh_token is not None
    assert open_tokens == 1  # only the one issued by the Google sign-in


@requires_db
async def test_a_disabled_account_is_refused(world: World) -> None:
    account = await world.password_account("off@example.org")
    account.account_state = AccountState.DISABLED
    await world.s.db.flush()

    with pytest.raises(GoogleSignInFailed):
        await world.sign("sign_in", person("g-8", "off@example.org"))

    assert await world.count(LinkedIdentity) == 0
    assert await _reasons(world.s.db) == ["disabled"]


@requires_db
@pytest.mark.parametrize("allowed", [True, False])
async def test_an_existing_admin_may_use_google_only_while_allowed(
    db: AsyncSession, allowed: bool
) -> None:
    world = make_world(db, google_admin_allowed=allowed)
    admin = Account(
        id=uuid.uuid4(),
        email="admin@example.org",
        email_normalized="admin@example.org",
        hashed_password=UNUSABLE_PASSWORD,
        role=Role.HL_ADMIN,
        account_state=AccountState.ACTIVE,
    )
    db.add(admin)
    await db.flush()

    if allowed:
        signed = _signed_in(await world.sign("sign_in", person("g-9", "admin@example.org")))
        assert signed.session.account.role is Role.HL_ADMIN
    else:
        with pytest.raises(GoogleSignInFailed):
            await world.sign("sign_in", person("g-9", "admin@example.org"))
        assert await _reasons(db) == ["admin_not_allowed"]


@requires_db
async def test_an_email_google_did_not_verify_is_refused(world: World) -> None:
    await world.password_account("victim@example.org")

    with pytest.raises(GoogleSignInFailed):
        await world.sign("sign_in", person("g-10", "victim@example.org", verified=False))
    with pytest.raises(GoogleSignInFailed):
        await world.sign(
            "sign_up", person("g-11", "x@example.org", verified=False), role=Role.CANDIDATE
        )

    assert await world.count(LinkedIdentity) == 0
    assert await world.count(Account) == 1
    assert await _reasons(world.s.db) == ["email_not_verified", "email_not_verified"]


@requires_db
async def test_without_automatic_linking_the_person_links_from_their_account(
    db: AsyncSession,
) -> None:
    world = make_world(db, google_auto_link=False)
    account = await world.password_account("manual@example.org")

    with pytest.raises(GoogleLinkRequired):
        await world.sign("sign_in", person("g-12", "manual@example.org"))
    assert await world.count(LinkedIdentity) == 0

    assert isinstance(
        await world.sign("link", person("g-12", "manual@example.org"), account_id=account.id),
        Linked,
    )
    signed = _signed_in(await world.sign("sign_in", person("g-12", "manual@example.org")))
    assert signed.session.account.id == account.id


# --- links and unlinks (4.3 to 4.6) -----------------------------------------------


@requires_db
async def test_a_google_account_linked_elsewhere_cannot_be_linked_again(world: World) -> None:
    await world.sign("sign_up", person("g-13", "first@example.org"), role=Role.CANDIDATE)
    other_id = (await world.password_account("second@example.org")).id

    with pytest.raises(GoogleSignInFailed):
        await world.sign("link", person("g-13", "first@example.org"), account_id=other_id)

    assert await world.count(LinkedIdentity, LinkedIdentity.account_id == other_id) == 0
    assert await _reasons(world.s.db) == ["linked_elsewhere"]


@requires_db
async def test_google_is_removed_only_while_a_password_remains(world: World) -> None:
    signed = _signed_in(
        await world.sign("sign_up", person("g-14", "only@example.org"), role=Role.CANDIDATE)
    )
    both = await world.password_account("both@example.org")
    await world.sign("link", person("g-15", "both@example.org"), account_id=both.id)

    with pytest.raises(PasswordRequired):
        await world.google.unlink(account_id=signed.session.account.id)
    await world.google.unlink(account_id=both.id)
    await world.google.unlink(account_id=both.id)  # idempotent

    assert await world.count(LinkedIdentity, LinkedIdentity.account_id == both.id) == 0
    assert (
        await world.count(LinkedIdentity, LinkedIdentity.account_id == signed.session.account.id)
        == 1
    )
    assert len(await world.s.audit_entries(audit.GOOGLE_UNLINKED)) == 1


# --- the attempt is spent, whatever Google answers ---------------------------------


@requires_db
async def test_a_replayed_callback_is_refused_even_after_a_failed_exchange(world: World) -> None:
    started = await world.google.start(intent="sign_in")

    with pytest.raises(GoogleSignInFailed):
        await world.google.complete(
            state=started.attempt.state, binding=started.attempt.binding, code="not-a-code"
        )
    with pytest.raises(GoogleSignInFailed) as replay:
        await world.google.complete(
            state=started.attempt.state, binding=started.attempt.binding, code="not-a-code"
        )

    assert replay.value.reason == "replayed"
    assert await _reasons(world.s.db) == ["google_refused", "replayed"]


@requires_db
async def test_refusals_are_audited_without_an_email_or_a_google_id(world: World) -> None:
    await world.password_account("quiet@example.org")
    with pytest.raises(GoogleSignInFailed):
        await world.sign("sign_in", person("g-secret-id", "quiet@example.org", verified=False))

    blob = repr(
        [
            (e.action, e.before, e.after)
            for e in await world.s.audit_entries()
            if e.after and e.after.get("method")
        ]
    )
    assert "quiet@example.org" not in blob and "g-secret-id" not in blob


# --- property: no admin through Google, one Account per email (3.4, 10.2) ---------

EMAILS = ["a@example.org", "A@example.org", "b@example.org"]
SUBJECTS = ["g-a", "g-b", "g-c"]
step = st.tuples(
    st.sampled_from(["sign_in", "sign_up", "choose"]),
    st.sampled_from(SUBJECTS),
    st.sampled_from(EMAILS),
    st.booleans(),
    st.sampled_from(list(Role)),
)


@db_property
@given(steps=st.lists(step, min_size=1, max_size=6))
async def test_no_sequence_creates_an_admin_or_a_second_account_per_email(
    db_engine: AsyncEngine, steps: list[tuple[str, str, str, bool, Role]]
) -> None:
    async with rollback_session(db_engine) as db:
        world = make_world(db)
        tickets: list[str] = []
        for kind, subject, email, verified, role in steps:
            identity = person(subject, email, verified=verified)
            try:
                if kind == "choose" and tickets:
                    await world.google.choose_role(ticket=tickets.pop(), role=role)
                elif kind == "sign_up":
                    await world.sign("sign_up", identity, role=role)
                else:
                    outcome = await world.sign("sign_in", identity)
                    if isinstance(outcome, ChooseRole):
                        tickets.append(outcome.ticket)
            except (GoogleSignInFailed, Forbidden):
                pass

        assert await world.count(Account, Account.role == Role.HL_ADMIN) == 0
        per_email = (
            await db.execute(
                select(Account.email_normalized, func.count()).group_by(Account.email_normalized)
            )
        ).all()
        assert all(count == 1 for _, count in per_email)
        per_subject = (
            await db.execute(
                select(LinkedIdentity.subject, func.count()).group_by(LinkedIdentity.subject)
            )
        ).all()
        assert all(count == 1 for _, count in per_subject)
