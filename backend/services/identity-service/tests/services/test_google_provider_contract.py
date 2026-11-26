"""One contract for every GoogleIdentityProvider (google-sign-in task 1.3).

The fake provider every other test relies on must refuse exactly what Google
refuses, or a test could pass against the fake while the real flow is open. Each
case below runs against both providers: the fake, and the OpenID Connect
provider talking to a local stand-in for Google (``httpx.MockTransport``, a key
made here, no network). Where a check belongs to Google's token endpoint (the
PKCE verifier, the redirect URI) the stand-in refuses the code as Google does.

Unavailability (timeouts, 5xx, unreachable keys) exists only for a provider that
talks to a network, so those cases run against the OpenID Connect provider only.
The startup checks of the settings are in ``test_google_provider.py``.
"""

import hashlib
import hmac
import itertools
import json
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol
from urllib.parse import parse_qs

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.services.auth_provider.google import (
    GoogleIdentity,
    GoogleIdentityProvider,
    GoogleRefused,
    GoogleUnavailable,
    code_challenge,
)
from app.services.auth_provider.google_fake import FakeGoogleProvider
from app.services.auth_provider.google_oidc import JWKS_URL, TOKEN_URL, OidcGoogleProvider

CLIENT_ID = "client-1.apps.googleusercontent.com"
CALLBACK = "http://localhost:5173/auth/google/callback"
VERIFIER = "v" * 64
NONCE = "nonce-1"
PERSON = GoogleIdentity(
    subject="google-123", email="lina@example.org", email_verified=True, name="Lina"
)


class Harness(Protocol):
    """Makes codes for one provider, the way its Google would issue them."""

    @property
    def provider(self) -> GoogleIdentityProvider: ...

    def code(
        self,
        identity: GoogleIdentity = PERSON,
        *,
        nonce: str = NONCE,
        expired: bool = False,
        audience: str | None = None,
        issuer: str | None = None,
        foreign_signer: bool = False,
    ) -> str: ...


# --- the fake provider ------------------------------------------------------------


class FakeHarness:
    def __init__(self) -> None:
        self.now = datetime.now(UTC)
        self.secret = "contract-secret"
        self.provider = FakeGoogleProvider(
            secret=self.secret, authorize_url="http://x/fake", clock=lambda: self.now
        )

    def code(
        self,
        identity: GoogleIdentity = PERSON,
        *,
        nonce: str = NONCE,
        expired: bool = False,
        audience: str | None = None,
        issuer: str | None = None,
        foreign_signer: bool = False,
    ) -> str:
        issued = self.now - timedelta(hours=1) if expired else self.now
        claims = {
            "iss": issuer or "fake-google",
            "aud": audience or "fake-google-code",
            "sub": identity.subject,
            "email": identity.email,
            "email_verified": identity.email_verified,
            "name": identity.name,
            "nonce": nonce,
            "cc": code_challenge(VERIFIER),
            "redirect_uri": CALLBACK,
            "iat": int(issued.timestamp()),
            "exp": int((issued + timedelta(seconds=120)).timestamp()),
        }
        secret = "someone-else" if foreign_signer else self.secret
        key = hmac.new(secret.encode(), b"fake-google-code", hashlib.sha256).hexdigest()
        return jwt.encode(claims, key, algorithm="HS256")


# --- the OpenID Connect provider and a stand-in for Google ------------------------


class GoogleStandIn:
    """Google's token and key endpoints. Codes are issued by ``code`` and used once."""

    def __init__(self) -> None:
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.codes: dict[str, str] = {}  # code -> ID token
        self.counter = itertools.count()
        self.token_failure: Callable[[], httpx.Response] | None = None
        self.keys_failure: Callable[[], httpx.Response] | None = None

    def jwks(self) -> dict[str, Any]:
        public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self.key.public_key()))
        public.update({"kid": "key-1", "use": "sig", "alg": "RS256"})
        return {"keys": [public]}

    def handler(self, request: httpx.Request) -> httpx.Response:
        if str(request.url) == JWKS_URL:
            return (
                self.keys_failure() if self.keys_failure else httpx.Response(200, json=self.jwks())
            )
        if str(request.url) != TOKEN_URL:
            return httpx.Response(404)
        if self.token_failure:
            return self.token_failure()
        form = {key: values[0] for key, values in parse_qs(request.content.decode()).items()}
        id_token = self.codes.pop(form.get("code", ""), None)
        # Google checks the PKCE verifier and the redirect URI itself (invalid_grant).
        if (
            id_token is None
            or form.get("redirect_uri") != CALLBACK
            or form.get("code_verifier") != VERIFIER
            or form.get("client_id") != CLIENT_ID
        ):
            return httpx.Response(400, json={"error": "invalid_grant"})
        return httpx.Response(200, json={"access_token": "ya29.x", "id_token": id_token})


class OidcHarness:
    def __init__(self) -> None:
        self.google = GoogleStandIn()
        self.provider = OidcGoogleProvider(
            client_id=CLIENT_ID,
            client_secret="client-secret",
            timeout_seconds=5,
            transport=httpx.MockTransport(self.google.handler),
        )

    def code(
        self,
        identity: GoogleIdentity = PERSON,
        *,
        nonce: str = NONCE,
        expired: bool = False,
        audience: str | None = None,
        issuer: str | None = None,
        foreign_signer: bool = False,
    ) -> str:
        now = int(time.time()) - (7200 if expired else 0)
        claims = {
            "iss": issuer or "https://accounts.google.com",
            "aud": audience or CLIENT_ID,
            "sub": identity.subject,
            "email": identity.email,
            "email_verified": identity.email_verified,
            "name": identity.name,
            "nonce": nonce,
            "iat": now,
            "exp": now + 3600,
        }
        key = self.google.other_key if foreign_signer else self.google.key
        id_token = jwt.encode(claims, key, algorithm="RS256", headers={"kid": "key-1"})
        code = f"code-{next(self.google.counter)}"
        self.google.codes[code] = id_token
        return code


@pytest.fixture(params=["fake", "oidc"])
def harness(request: pytest.FixtureRequest) -> Harness:
    return FakeHarness() if request.param == "fake" else OidcHarness()


@pytest.fixture
def oidc() -> OidcHarness:
    return OidcHarness()


async def _exchange(
    harness: Harness, code: str, *, verifier: str = VERIFIER, redirect: str = CALLBACK
) -> GoogleIdentity:
    return await harness.provider.exchange(
        code=code, code_verifier=verifier, redirect_uri=redirect, nonce=NONCE
    )


# --- the contract -----------------------------------------------------------------


async def test_a_good_code_returns_the_identity(harness: Harness) -> None:
    assert await _exchange(harness, harness.code()) == PERSON


async def test_an_unverified_email_is_reported_not_hidden(harness: Harness) -> None:
    unverified = GoogleIdentity(subject="g-2", email="x@example.org", email_verified=False)

    assert (await _exchange(harness, harness.code(unverified))).email_verified is False


async def test_a_wrong_verifier_is_refused(harness: Harness) -> None:
    with pytest.raises(GoogleRefused):
        await _exchange(harness, harness.code(), verifier="w" * 64)


async def test_a_wrong_redirect_uri_is_refused(harness: Harness) -> None:
    with pytest.raises(GoogleRefused):
        await _exchange(harness, harness.code(), redirect="http://evil.example/callback")


async def test_a_wrong_nonce_is_refused(harness: Harness) -> None:
    with pytest.raises(GoogleRefused):
        await _exchange(harness, harness.code(nonce="nonce-of-another-attempt"))


async def test_an_expired_code_or_token_is_refused(harness: Harness) -> None:
    with pytest.raises(GoogleRefused):
        await _exchange(harness, harness.code(expired=True))


async def test_a_token_for_another_application_is_refused(harness: Harness) -> None:
    with pytest.raises(GoogleRefused):
        await _exchange(harness, harness.code(audience="another-client.apps.example"))


async def test_a_token_from_another_issuer_is_refused(harness: Harness) -> None:
    with pytest.raises(GoogleRefused):
        await _exchange(harness, harness.code(issuer="https://evil.example"))


async def test_a_token_signed_by_someone_else_is_refused(harness: Harness) -> None:
    with pytest.raises(GoogleRefused):
        await _exchange(harness, harness.code(foreign_signer=True))


async def test_a_code_works_at_most_once(harness: Harness) -> None:
    """Google refuses a second use; the fake relies on the attempt store (task 2.2)."""
    code = harness.code()
    await _exchange(harness, code)

    if isinstance(harness, OidcHarness):
        with pytest.raises(GoogleRefused):
            await _exchange(harness, code)


# --- unavailability: only a provider that talks to a network ----------------------


def _timeout() -> httpx.Response:
    raise httpx.ConnectTimeout("timed out")


@pytest.mark.parametrize(
    "failure",
    [
        _timeout,
        lambda: httpx.Response(503),
        lambda: httpx.Response(500, text="oops"),
        lambda: httpx.Response(200, text="not json"),
    ],
    ids=["timeout", "503", "500", "not-json"],
)
async def test_a_failing_token_endpoint_is_unavailable(
    oidc: OidcHarness, failure: Callable[[], httpx.Response]
) -> None:
    oidc.google.token_failure = failure

    with pytest.raises(GoogleUnavailable):
        await _exchange(oidc, oidc.code())


@pytest.mark.parametrize(
    "failure",
    [_timeout, lambda: httpx.Response(503), lambda: httpx.Response(200, json={"keys": "x"})],
    ids=["timeout", "503", "bad-keys"],
)
async def test_unreachable_signing_keys_are_unavailable(
    oidc: OidcHarness, failure: Callable[[], httpx.Response]
) -> None:
    oidc.google.keys_failure = failure

    with pytest.raises(GoogleUnavailable):
        await _exchange(oidc, oidc.code())


async def test_an_answer_without_an_id_token_is_refused(oidc: OidcHarness) -> None:
    oidc.google.token_failure = lambda: httpx.Response(200, json={"access_token": "ya29.x"})

    with pytest.raises(GoogleRefused):
        await _exchange(oidc, oidc.code())
