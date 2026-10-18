"""End-to-end flows through the ASGI app against a real database (integration)."""

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.api.deps import get_clock
from app.core.config import get_settings
from app.db.session import get_session
from app.main import create_app
from app.models.enums import Role
from app.services.seed import seed_admin
from tests.conftest import rollback_session
from tests.fakes import FakeClock, RecordingNotifier, make_provider, make_settings

pytestmark = pytest.mark.integration

PASSWORD = "correct horse battery staple"
ADMIN_EMAIL = "root@hasoub.org"


@dataclass
class Harness:
    client: AsyncClient
    notifier: RecordingNotifier
    clock: FakeClock
    db: AsyncSession

    async def register(self, email: str, role: str = "Candidate", **extra: Any) -> Response:
        payload = {"email": email, "password": PASSWORD, "role": role, **extra}
        return await self.client.post("/auth/register", json=payload)

    async def login(self, email: str, password: str = PASSWORD) -> Response:
        return await self.client.post("/auth/login", json={"email": email, "password": password})

    async def active_user(self, email: str, role: str = "Candidate") -> dict[str, Any]:
        assert (await self.register(email, role)).status_code == 201
        token = self.notifier.last_verification(email)
        assert (await self.client.post("/auth/verify-email", json={"token": token})).is_success
        response = await self.login(email)
        assert response.status_code == 200
        body: dict[str, Any] = response.json()
        return body

    async def admin(self) -> dict[str, Any]:
        response = await self.login(ADMIN_EMAIL)
        assert response.status_code == 200
        body: dict[str, Any] = response.json()
        return body


def bearer(tokens: dict[str, Any]) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


@pytest.fixture
async def h(db_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Harness]:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://unused:unused@localhost/unused")
    get_settings.cache_clear()
    settings = make_settings(seed_admin_email=ADMIN_EMAIL, seed_admin_password=PASSWORD)
    clock = FakeClock()
    provider = make_provider(clock)
    notifier = RecordingNotifier()
    app = create_app()
    get_settings.cache_clear()
    app.state.auth_provider = provider
    app.state.token_notifier = notifier
    async with rollback_session(db_engine) as db:

        async def session_override() -> AsyncIterator[AsyncSession]:
            yield db

        app.dependency_overrides[get_session] = session_override
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_clock] = lambda: clock
        await seed_admin(db, provider, settings, clock)
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            yield Harness(client=client, notifier=notifier, clock=clock, db=db)


async def test_register_verify_login_refresh_logout_reset(h: Harness) -> None:
    email = "flow@hasoub.org"
    registered = await h.register(email, "Referrer")
    assert registered.status_code == 201
    body = registered.json()
    assert body["role"] == "Referrer"
    assert body["account_state"] == "Unverified"
    assert "password" not in str(body) and "hashed" not in str(body)

    unverified = await h.login(email)
    assert unverified.status_code == 403
    assert unverified.json()["error"]["code"] == "verification_required"

    resent = await h.client.post("/auth/resend-verification", json={"email": email})
    assert resent.status_code == 202
    first, second = h.notifier.verification[email]
    stale = await h.client.post("/auth/verify-email", json={"token": first})
    assert stale.status_code == 400
    verified = await h.client.post("/auth/verify-email", json={"token": second})
    assert verified.json()["account_state"] == "Active"

    tokens = (await h.login(email)).json()
    assert tokens["token_type"] == "bearer"
    assert tokens["expires_in"] == 900
    me = await h.client.get("/auth/me", headers=bearer(tokens))
    assert me.json()["email"] == email

    refreshed = await h.client.post(
        "/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert refreshed.status_code == 200
    new_tokens = refreshed.json()
    reused = await h.client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert reused.status_code == 401

    logout = await h.client.post(
        "/auth/logout", json={"refresh_token": new_tokens["refresh_token"]}
    )
    assert logout.status_code == 204
    after_logout = await h.client.post(
        "/auth/refresh", json={"refresh_token": new_tokens["refresh_token"]}
    )
    assert after_logout.status_code == 401

    other_session = (await h.login(email)).json()
    ack = await h.client.post("/auth/password-reset/request", json={"email": email})
    assert ack.status_code == 202
    weak = await h.client.post(
        "/auth/password-reset/confirm",
        json={"token": h.notifier.last_reset(email), "password": "short"},
    )
    assert weak.status_code == 422
    assert weak.json()["error"]["field"] == "password"
    reset = await h.client.post(
        "/auth/password-reset/confirm",
        json={"token": h.notifier.last_reset(email), "password": "a brand new password"},
    )
    assert reset.status_code == 204
    assert (await h.login(email)).status_code == 401
    assert (await h.login(email, "a brand new password")).status_code == 200
    revoked = await h.client.post(
        "/auth/refresh", json={"refresh_token": other_session["refresh_token"]}
    )
    assert revoked.status_code == 401


async def test_expired_access_token_is_unauthenticated(h: Harness) -> None:
    tokens = await h.active_user("expiring@hasoub.org")
    h.clock.advance(900)
    response = await h.client.get("/auth/me", headers=bearer(tokens))
    assert response.status_code == 401


async def test_registration_errors_use_the_envelope(h: Harness) -> None:
    await h.register("dup@hasoub.org")
    duplicate = await h.register("DUP@Hasoub.org", "Referrer")
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "conflict"

    cases = [
        ({"email": "not-an-email", "password": PASSWORD, "role": "Candidate"}, "email"),
        ({"email": "a@hasoub.org", "password": "short", "role": "Candidate"}, "password"),
        ({"email": "a@hasoub.org", "password": "", "role": "Candidate"}, "password"),
        ({"email": "a@hasoub.org", "password": PASSWORD, "role": "Root"}, "role"),
        ({"email": "a@hasoub.org", "password": PASSWORD}, "role"),
    ]
    for payload, field in cases:
        response = await h.client.post("/auth/register", json=payload)
        assert response.status_code == 422, payload
        assert response.json()["error"]["field"] == field, payload


async def test_non_disclosing_responses(h: Harness) -> None:
    await h.active_user("known@hasoub.org")
    admin_known = await h.register("known@hasoub.org", "HL_Admin")
    admin_unknown = await h.register("unknown@hasoub.org", "HL_Admin")
    assert admin_known.status_code == admin_unknown.status_code == 403
    assert admin_known.json() == admin_unknown.json()

    unknown_login = await h.login("nobody@hasoub.org")
    wrong_password = await h.login("known@hasoub.org", "definitely the wrong one")
    assert unknown_login.status_code == wrong_password.status_code == 401
    assert unknown_login.json() == wrong_password.json()

    reset_known = await h.client.post(
        "/auth/password-reset/request", json={"email": "known@hasoub.org"}
    )
    reset_unknown = await h.client.post(
        "/auth/password-reset/request", json={"email": "x@hasoub.org"}
    )
    assert reset_known.status_code == reset_unknown.status_code == 202
    assert reset_known.json() == reset_unknown.json()


async def test_admin_role_and_state_administration(h: Harness) -> None:
    admin = await h.admin()
    created = await h.client.post(
        "/accounts",
        headers=bearer(admin),
        json={"email": "second.admin@hasoub.org", "password": PASSWORD, "role": "HL_Admin"},
    )
    assert created.status_code == 201
    assert created.json()["role"] == "HL_Admin"

    user = await h.active_user("promoted@hasoub.org")
    me = (await h.client.get("/auth/me", headers=bearer(user))).json()
    promoted = await h.client.patch(
        f"/accounts/{me['id']}/role", headers=bearer(admin), json={"role": "Referrer"}
    )
    assert promoted.json()["role"] == "Referrer"
    invalid = await h.client.patch(
        f"/accounts/{me['id']}/role", headers=bearer(admin), json={"role": "Owner"}
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["field"] == "role"

    disabled = await h.client.patch(
        f"/accounts/{me['id']}/state", headers=bearer(admin), json={"account_state": "Disabled"}
    )
    assert disabled.json()["account_state"] == "Disabled"
    assert (await h.client.get("/auth/me", headers=bearer(user))).status_code == 401
    assert (await h.login("promoted@hasoub.org")).status_code == 401
    reactivated = await h.client.patch(
        f"/accounts/{me['id']}/state", headers=bearer(admin), json={"account_state": "Active"}
    )
    assert reactivated.json()["account_state"] == "Active"
    assert (await h.login("promoted@hasoub.org")).status_code == 200

    missing = await h.client.patch(
        f"/accounts/{uuid.uuid4()}/role", headers=bearer(admin), json={"role": "Referrer"}
    )
    assert missing.status_code == 404


async def test_listing_applies_the_row_level_rule(h: Harness) -> None:
    admin = await h.admin()
    alice = await h.active_user("alice@hasoub.org")
    await h.active_user("bob@hasoub.org", "Referrer")
    everyone = (await h.client.get("/accounts", headers=bearer(admin))).json()
    assert {a["email"] for a in everyone} == {ADMIN_EMAIL, "alice@hasoub.org", "bob@hasoub.org"}
    own = (await h.client.get("/accounts", headers=bearer(alice))).json()
    assert [a["email"] for a in own] == ["alice@hasoub.org"]
    probe = await h.client.get(
        "/accounts", params={"email": "bob@hasoub.org"}, headers=bearer(alice)
    )
    assert probe.json() == []


PROTECTED: list[tuple[str, str, frozenset[Role]]] = [
    ("GET", "/auth/me", frozenset(Role)),
    ("GET", "/accounts", frozenset(Role)),
    ("POST", "/accounts", frozenset({Role.HL_ADMIN})),
    ("PATCH", "/accounts/{id}/role", frozenset({Role.HL_ADMIN})),
    ("PATCH", "/accounts/{id}/state", frozenset({Role.HL_ADMIN})),
]


async def test_rbac_matrix(h: Harness) -> None:
    sessions = {
        Role.HL_ADMIN: await h.admin(),
        Role.CANDIDATE: await h.active_user("cand@hasoub.org", "Candidate"),
        Role.REFERRER: await h.active_user("ref@hasoub.org", "Referrer"),
    }
    target = (await h.client.get("/auth/me", headers=bearer(sessions[Role.CANDIDATE]))).json()["id"]
    bodies = {
        "/accounts": {"email": "matrix@hasoub.org", "password": PASSWORD, "role": "Candidate"},
        "/accounts/{id}/role": {"role": "Candidate"},
        "/accounts/{id}/state": {"account_state": "Active"},
    }
    for method, template, allowed in PROTECTED:
        path = template.replace("{id}", target)
        body = bodies.get(template) if method != "GET" else None
        for headers in ({}, {"Authorization": "Bearer garbage"}):
            response = await h.client.request(method, path, headers=headers, json=body)
            assert response.status_code == 401, (method, path, headers)
        for role, tokens in sessions.items():
            response = await h.client.request(method, path, headers=bearer(tokens), json=body)
            if role in allowed:
                assert response.status_code in (200, 201), (method, path, role, response.text)
            else:
                assert response.status_code == 403, (method, path, role)
                assert response.json()["error"]["code"] == "forbidden"
        if method == "POST":
            bodies["/accounts"] = {**bodies["/accounts"], "email": "matrix2@hasoub.org"}
