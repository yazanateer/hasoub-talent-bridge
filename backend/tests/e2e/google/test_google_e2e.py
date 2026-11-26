"""Sign up and sign in with Google end to end, through the fake provider (google-sign-in 6.1).

Black box: identity-service and candidate-service run as real processes started by
``harness.start_stack``; this test only speaks HTTP, as the browser and the
Frontend would. The fake consent page stands in for Google.
"""

import uuid
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from harness import Stack, start_stack

pytestmark = pytest.mark.e2e

FRONTEND = "http://frontend.e2e"
CALLBACK = f"{FRONTEND}/auth/google/callback"
COOKIE = "hl_google_binding"
GOOGLE = {
    "GOOGLE_SIGN_IN_ENABLED": "true",
    "GOOGLE_PROVIDER": "fake",
    "EMAIL_LINK_BASE_URL": FRONTEND,
    # .env.example names the local Frontend's callback explicitly.
    "GOOGLE_REDIRECT_URI": CALLBACK,
    "TOKEN_NOTIFIER": "email",
}


@pytest.fixture(scope="module")
def stack() -> Any:
    with start_stack(
        ["identity", "candidate"],
        {"identity": GOOGLE},
        frontend=FRONTEND,
        from_env_example=True,
    ) as running:
        yield running


class Browser:
    """One browser: it keeps the binding cookie between start and callback."""

    def __init__(self, stack: Stack) -> None:
        self.identity: httpx.Client = stack.clients["identity"]
        self.binding: str | None = None
        self.callback: dict[str, str] = {}

    def start(self, **body: Any) -> httpx.Response:
        response = self.identity.post("/auth/google/start", json=body)
        response.raise_for_status()
        self.binding = response.cookies.get(COOKIE)
        return response

    def consent(self, started: httpx.Response, email: str, name: str) -> None:
        """What the person does on the (fake) Google page."""
        query = parse_qs(urlsplit(started.json()["authorization_url"]).query)
        form = {key: query[key][0] for key in ("state", "nonce", "code_challenge", "redirect_uri")}
        form.update(email=email, name=name, email_verified="true", decision="allow")
        redirect = self.identity.post("/auth/google/fake/authorize", data=form)
        assert redirect.status_code == 303
        target = urlsplit(redirect.headers["location"])
        assert f"{target.scheme}://{target.netloc}{target.path}" == CALLBACK
        self.callback = {key: values[0] for key, values in parse_qs(target.query).items()}

    def complete(self) -> httpx.Response:
        """What the Frontend's callback page sends, from the same browser."""
        return self.identity.post(
            "/auth/google/complete",
            json={"code": self.callback["code"], "state": self.callback["state"]},
            headers={"Cookie": f"{COOKIE}={self.binding}"},
        )


def bearer(body: dict[str, Any]) -> dict[str, str]:
    return {"Authorization": f"Bearer {body['token']['access_token']}"}


def test_sign_up_then_sign_in_with_google_reaches_the_same_account(stack: Stack) -> None:
    email = f"demo.google.{uuid.uuid4().hex[:8]}@example.org"
    assert stack.identity.get("/auth/options").json() == {"google": True}

    # Sign up as a Candidate from the sign-up page.
    browser = Browser(stack)
    browser.consent(browser.start(intent="sign_up", role="Candidate"), email, "Lina Haddad")
    signed_up = browser.complete()
    first = signed_up.json()
    assert signed_up.status_code == 200, signed_up.text
    assert (first["outcome"], first["new_account"]) == ("session", True)
    # The Frontend offers this name on the registration form (3.7).
    assert first["name"] == "Lina Haddad"
    me = stack.identity.get("/auth/me", headers=bearer(first)).json()
    assert (me["email"], me["role"], me["account_state"]) == (email, "Candidate", "Active")
    assert stack.identity.get("/auth/sign-in-methods", headers=bearer(first)).json() == {
        "email": False,
        "google": True,
    }

    # Another service accepts the session: the Candidate has no record yet and
    # goes on to register, exactly as after a verified email sign-up (3.5, 3.6).
    record = stack.candidate.get("/candidates/me", headers=bearer(first))
    assert record.status_code == 404, record.text

    # Signing out leaves the Account; signing in again with Google reaches it.
    again = Browser(stack)
    again.consent(again.start(intent="sign_in"), email, "Lina Haddad")
    second = again.complete().json()
    assert (second["outcome"], second["new_account"]) == ("session", False)
    assert stack.identity.get("/auth/me", headers=bearer(second)).json()["id"] == me["id"]

    # The first callback, replayed, is refused and opens nothing (6.2, 10.4).
    replay = browser.complete()
    assert (replay.status_code, replay.json()["error"]["code"]) == (400, "google_sign_in_failed")

    # A brand new Account gets no "Google sign-in was added" notice (2.5).
    assert all("Google" not in caught.message["Subject"] for caught in stack.smtp.to(email))


def test_a_callback_from_another_browser_is_refused(stack: Stack) -> None:
    email = f"demo.google.{uuid.uuid4().hex[:8]}@example.org"
    browser = Browser(stack)
    browser.consent(browser.start(intent="sign_in"), email, "Someone")
    browser.binding = "someone-elses-cookie"

    refused = browser.complete()

    assert (refused.status_code, refused.json()["error"]["code"]) == (400, "google_sign_in_failed")
