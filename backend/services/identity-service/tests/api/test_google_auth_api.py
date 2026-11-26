"""The Google sign-in API through the ASGI app (google-sign-in task 4.2).

Runs against a real database inside one rolled-back transaction, with the fake
provider (no network). The binding cookie is set on the path the browser uses
through the single API origin, ``/api/identity/auth/google``; this client calls
the service directly, so tests pass the cookie explicitly.
"""

import logging
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from httpx import ASGITransport, AsyncClient, QueryParams, Response
from sqlalchemy import inspect, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.api.deps import get_clock
from app.api.google_auth import BINDING_COOKIE, COOKIE_PATH, fake_subject, safe_return_to
from app.core.config import Settings, get_settings
from app.db.session import get_session
from app.main import create_app
from app.models.account import Account
from app.models.enums import AccountState
from app.models.google_attempt import GoogleAttempt
from app.services.auth_provider.google import GoogleIdentity, GoogleUnavailable
from app.services.auth_provider.google_fake import FakeGoogleProvider
from tests.conftest import requires_db, rollback_session
from tests.fakes import FakeClock, RecordingNotifier, make_provider, make_settings

pytestmark = pytest.mark.integration

PASSWORD = "correct horse battery staple"
FORM = {"content-type": "application/x-www-form-urlencoded"}


@dataclass
class Google:
    """One browser: the cookie it holds and the values Google gave it back."""

    binding: str | None = None
    callback: dict[str, str] = field(default_factory=dict)


@dataclass
class Harness:
    client: AsyncClient
    db: AsyncSession
    notifier: RecordingNotifier
    settings: Settings

    async def start(self, **body: Any) -> tuple[Response, Google]:
        response = await self.client.post("/auth/google/start", json=body)
        return response, Google(binding=response.cookies.get(BINDING_COOKIE))

    async def consent(
        self,
        response: Response,
        browser: Google,
        email: str,
        *,
        verified: bool = True,
        **extra: str,
    ) -> Google:
        query = parse_qs(urlsplit(response.json()["authorization_url"]).query)
        form = {key: query[key][0] for key in ("state", "nonce", "code_challenge", "redirect_uri")}
        form.update(email=email, name="Lina", email_verified="true" if verified else "", **extra)
        redirect = await self.client.post(
            "/auth/google/fake/authorize", content=str(QueryParams(form)), headers=FORM
        )
        assert redirect.status_code == 303
        back = parse_qs(urlsplit(redirect.headers["location"]).query)
        browser.callback = {key: values[0] for key, values in back.items()}
        return browser

    async def complete(self, browser: Google, *, cookie: str | None = "same") -> Response:
        binding = browser.binding if cookie == "same" else cookie
        headers = {"Cookie": f"{BINDING_COOKIE}={binding}"} if binding else {}
        body = {"code": browser.callback["code"], "state": browser.callback["state"]}
        return await self.client.post("/auth/google/complete", json=body, headers=headers)

    async def google(self, email: str, *, verified: bool = True, **start: Any) -> Response:
        started, browser = await self.start(**(start or {"intent": "sign_in"}))
        assert started.status_code == 200, started.text
        await self.consent(started, browser, email, verified=verified)
        return await self.complete(browser)

    async def password_user(self, email: str) -> dict[str, Any]:
        register = {"email": email, "password": PASSWORD, "role": "Candidate"}
        assert (await self.client.post("/auth/register", json=register)).status_code == 201
        token = self.notifier.last_verification(email)
        assert (await self.client.post("/auth/verify-email", json={"token": token})).is_success
        login = await self.client.post("/auth/login", json={"email": email, "password": PASSWORD})
        body: dict[str, Any] = login.json()
        return body


def bearer(token: dict[str, Any]) -> dict[str, str]:
    return {"Authorization": f"Bearer {token['access_token']}"}


async def _harness(
    db_engine: AsyncEngine,
    monkeypatch: pytest.MonkeyPatch,
    *,
    google: object = "fake",
    **settings_overrides: object,
) -> AsyncIterator[Harness]:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://unused:unused@localhost/unused")
    get_settings.cache_clear()
    settings = make_settings(google_sign_in_enabled=True, **settings_overrides)
    clock = FakeClock()
    notifier = RecordingNotifier()
    app = create_app()
    get_settings.cache_clear()
    app.state.auth_provider = make_provider(clock)
    app.state.token_notifier = notifier
    app.state.google_provider = (
        FakeGoogleProvider(secret="test", authorize_url="http://x/fake", clock=clock)
        if google == "fake"
        else google
    )
    async with rollback_session(db_engine) as db:

        async def session_override() -> AsyncIterator[AsyncSession]:
            yield db

        app.dependency_overrides[get_session] = session_override
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_clock] = lambda: clock
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            yield Harness(client=client, db=db, notifier=notifier, settings=settings)


@pytest.fixture
async def h(db_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Harness]:
    async for harness in _harness(db_engine, monkeypatch):
        yield harness


# --- options and switched off (1.1 to 1.4, 9.1) ---------------------------------


@requires_db
async def test_options_say_whether_google_is_offered(
    db_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    async for on in _harness(db_engine, monkeypatch):
        assert (await on.client.get("/auth/options")).json() == {"google": True}
    async for off in _harness(db_engine, monkeypatch, google=None):
        assert (await off.client.get("/auth/options")).json() == {"google": False}
        for method, path in (
            ("POST", "/auth/google/start"),
            ("POST", "/auth/google/complete"),
            ("POST", "/auth/google/role"),
        ):
            response = await off.client.request(
                method,
                path,
                json={
                    "intent": "sign_in",
                    "code": "c",
                    "state": "s",
                    "ticket": "t",
                    "role": "Candidate",
                },
            )
            assert (response.status_code, response.json()["error"]["code"]) == (
                404,
                "google_disabled",
            )


# --- start and the cookie (6.1) ---------------------------------------------------


@requires_db
async def test_start_sets_a_protected_cookie_for_the_google_routes(h: Harness) -> None:
    response, browser = await h.start(intent="sign_in")

    cookie = response.headers["set-cookie"]
    assert response.status_code == 200
    assert browser.binding and browser.binding in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert f"Path={COOKIE_PATH}" in cookie
    assert "Max-Age=600" in cookie
    assert "Secure" not in cookie  # local development over http
    assert urlsplit(response.json()["authorization_url"]).path == "/fake"


@requires_db
async def test_outside_dev_the_cookie_is_secure(
    db_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    async for prod in _harness(db_engine, monkeypatch, app_env="prod"):
        response, _ = await prod.start(intent="sign_in")
        assert "Secure" in response.headers["set-cookie"]


@requires_db
@pytest.mark.parametrize("role", ["HL_Admin", None])
async def test_a_sign_up_may_ask_only_for_candidate_or_referrer(
    h: Harness, role: str | None
) -> None:
    response, _ = await h.start(intent="sign_up", role=role)

    assert (response.status_code, response.json()["error"]["code"]) == (403, "forbidden")
    assert BINDING_COOKIE not in response.headers.get("set-cookie", "")
    assert (await h.db.execute(select(GoogleAttempt))).first() is None


@requires_db
async def test_an_unknown_role_or_intent_is_a_validation_error(h: Harness) -> None:
    for body in ({"intent": "sign_up", "role": "Owner"}, {"intent": "steal"}):
        response = await h.client.post("/auth/google/start", json=body)
        assert response.status_code == 422


@requires_db
async def test_linking_needs_a_signed_in_person(h: Harness) -> None:
    response, _ = await h.start(intent="link")

    assert response.status_code == 401


# --- complete (2.2, 3.2, 7.3, 7.5) ------------------------------------------------


@requires_db
async def test_complete_returns_the_same_session_as_a_password_sign_in(h: Harness) -> None:
    password = await h.password_user("pw@example.org")
    response = await h.google(
        "google.user@example.org",
        intent="sign_up",
        role="Candidate",
        return_to="/candidate/register",
    )

    body = response.json()
    assert response.status_code == 200
    assert body["outcome"] == "session" and body["new_account"] is True
    assert body["return_to"] == "/candidate/register" and body["name"] == "Lina"
    assert set(body["token"]) == set(password)
    me = await h.client.get("/auth/me", headers=bearer(body["token"]))
    assert (me.status_code, me.json()["role"], me.json()["email"]) == (
        200,
        "Candidate",
        "google.user@example.org",
    )
    cleared = response.headers["set-cookie"]
    assert f'{BINDING_COOKIE}=""' in cleared and "Max-Age=0" in cleared


@requires_db
@pytest.mark.parametrize("cookie", [None, "someone-elses-cookie"])
async def test_complete_from_another_browser_is_refused(h: Harness, cookie: str | None) -> None:
    started, browser = await h.start(intent="sign_in")
    await h.consent(started, browser, "x@example.org")

    response = await h.complete(browser, cookie=cookie)

    assert (response.status_code, response.json()["error"]["code"]) == (
        400,
        "google_sign_in_failed",
    )


@requires_db
async def test_refusals_look_the_same_whether_or_not_an_account_exists(h: Harness) -> None:
    await h.password_user("exists@example.org")
    disabled = await h.password_user("disabled@example.org")
    account = await h.db.scalar(
        select(Account).where(Account.email_normalized == "disabled@example.org")
    )
    assert account is not None and disabled
    account.account_state = AccountState.DISABLED
    await h.db.flush()

    refusals = [
        await h.google("exists@example.org", verified=False),
        await h.google("nobody@example.org", verified=False),
        await h.google("disabled@example.org"),
    ]

    assert {r.status_code for r in refusals} == {400}
    assert len({r.text for r in refusals}) == 1


@requires_db
async def test_a_new_email_chooses_its_role(h: Harness) -> None:
    body = (await h.google("new.person@example.org")).json()
    assert body["outcome"] == "choose_role" and body["token"] is None

    admin = await h.client.post(
        "/auth/google/role", json={"ticket": body["ticket"], "role": "HL_Admin"}
    )
    unknown = await h.client.post(
        "/auth/google/role", json={"ticket": body["ticket"], "role": "Owner"}
    )
    chosen = await h.client.post(
        "/auth/google/role", json={"ticket": body["ticket"], "role": "Referrer"}
    )
    again = await h.client.post(
        "/auth/google/role", json={"ticket": body["ticket"], "role": "Referrer"}
    )

    assert (admin.status_code, unknown.status_code) == (403, 422)
    assert chosen.status_code == 200 and chosen.json()["outcome"] == "session"
    assert again.status_code == 400


@requires_db
async def test_return_to_never_leaves_the_platform(h: Harness) -> None:
    body = (
        await h.google(
            "lina@example.org", intent="sign_up", role="Candidate", return_to="//evil.example/x"
        )
    ).json()

    assert body["return_to"] is None


@pytest.mark.parametrize(
    ("value", "kept"),
    [
        ("/candidate/jobs?page=2", "/candidate/jobs?page=2"),
        ("/home", "/home"),
        ("//evil.example", None),
        ("/\\evil.example", None),
        ("https://evil.example/x", None),
        ("javascript:alert(1)", None),
        ("/x:y", None),
        ("/a\nb", None),
        ("", None),
        (None, None),
        ("/" + "a" * 2048, None),
    ],
)
def test_safe_return_to(value: str | None, kept: str | None) -> None:
    assert safe_return_to(value) == kept


# --- Google unavailable (7.2) ----------------------------------------------------


class GoogleDown(FakeGoogleProvider):
    async def exchange(
        self, *, code: str, code_verifier: str, redirect_uri: str, nonce: str
    ) -> GoogleIdentity:
        raise GoogleUnavailable("down")


@requires_db
async def test_google_down_is_503_and_password_sign_in_still_works(
    db_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    down = GoogleDown(secret="test", authorize_url="http://x/fake")
    async for h in _harness(db_engine, monkeypatch, google=down):
        password = await h.password_user("still.works@example.org")
        response = await h.google("someone@example.org")

        assert (response.status_code, response.json()["error"]["code"]) == (
            503,
            "google_unavailable",
        )
        assert "access_token" in password


# --- sign-in methods and unlinking (4.3 to 4.5) ----------------------------------


@requires_db
async def test_google_can_be_removed_only_while_a_password_remains(h: Harness) -> None:
    google_only = (
        await h.google("only.google@example.org", intent="sign_up", role="Candidate")
    ).json()["token"]
    both = await h.password_user("both@example.org")
    started = await h.client.post(
        "/auth/google/start", json={"intent": "link"}, headers=bearer(both)
    )
    browser = Google(binding=started.cookies.get(BINDING_COOKIE))
    await h.consent(started, browser, "both.gmail@example.org")
    assert (await h.complete(browser)).json()["outcome"] == "linked"

    methods = await h.client.get("/auth/sign-in-methods", headers=bearer(both))
    assert methods.json() == {"email": True, "google": True}
    refused = await h.client.delete("/auth/google/link", headers=bearer(google_only))
    removed = await h.client.delete("/auth/google/link", headers=bearer(both))

    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "password_required")
    assert removed.status_code == 204
    assert (await h.client.get("/auth/sign-in-methods", headers=bearer(both))).json() == {
        "email": True,
        "google": False,
    }
    assert (await h.client.get("/auth/sign-in-methods", headers=bearer(google_only))).json() == {
        "email": False,
        "google": True,
    }


@requires_db
async def test_signed_out_requests_are_401(h: Harness) -> None:
    assert (await h.client.get("/auth/sign-in-methods")).status_code == 401
    assert (await h.client.delete("/auth/google/link")).status_code == 401


# --- the fake consent page --------------------------------------------------------


@requires_db
async def test_the_fake_page_escapes_its_values_and_only_returns_home(h: Harness) -> None:
    redirect = h.settings.email_link_base_url + "/auth/google/callback"
    params = {"state": '"><script>x</script>', "nonce": "n", "code_challenge": "c"}

    page = await h.client.get(
        "/auth/google/fake/authorize", params={**params, "redirect_uri": redirect}
    )
    foreign = await h.client.get(
        "/auth/google/fake/authorize", params={**params, "redirect_uri": "https://evil.example/cb"}
    )
    cancel = await h.client.post(
        "/auth/google/fake/authorize",
        content=str(QueryParams({**params, "redirect_uri": redirect, "decision": "cancel"})),
        headers=FORM,
    )

    assert page.status_code == 200 and "<script>x</script>" not in page.text
    # Cancel must work with the email field still empty.
    assert re.search(r'value="cancel"[^>]*formnovalidate', page.text)
    assert foreign.status_code == 404
    assert parse_qs(urlsplit(cancel.headers["location"]).query)["error"] == ["access_denied"]


# --- nothing secret is kept (5.3, 5.7, 10.5) --------------------------------------


@requires_db
async def test_nothing_secret_is_kept_after_a_sign_in(
    h: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    email = "private.person@example.org"
    with caplog.at_level(logging.DEBUG):
        started, browser = await h.start(intent="sign_up", role="Candidate")
        await h.consent(started, browser, email)
        response = await h.complete(browser)
    assert response.status_code == 200

    attempt = await h.db.scalar(select(GoogleAttempt))
    assert attempt is not None
    assert attempt.nonce is None and attempt.code_verifier is None
    assert browser.binding is not None
    assert browser.binding not in repr(vars(attempt))
    assert browser.callback["state"] not in repr(vars(attempt))

    # No column anywhere can hold a Google token.
    columns = await h.db.run_sync(
        lambda session: {
            table: {column["name"] for column in inspect(session.connection()).get_columns(table)}
            for table in ("google_attempt", "linked_identity")
        }
    )
    assert not any(
        re.search("token|access|refresh|photo|picture", name)
        for names in columns.values()
        for name in names
    )

    app_records = [record for record in caplog.records if not record.name.startswith("httpx")]
    logged = " ".join(record.getMessage() for record in app_records)
    for secret in (
        email,
        fake_subject(email),
        browser.binding,
        browser.callback["code"],
        browser.callback["state"],
    ):
        assert secret and secret not in logged
