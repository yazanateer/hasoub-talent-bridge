"""The Google OpenID Connect provider against a local stand-in for Google (google-sign-in 1.2).

No test reaches Google: an ``httpx.MockTransport`` answers the token and key
endpoints with ID tokens signed by a key made here. The refusals shared with the
fake provider are covered by the contract test of task 1.3.
"""

import json
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core.config import Settings
from app.services.auth_provider.google import (
    GoogleIdentity,
    build_google_provider,
    code_challenge,
)
from app.services.auth_provider.google_oidc import (
    AUTHORIZE_URL,
    JWKS_URL,
    TOKEN_URL,
    OidcGoogleProvider,
)

CLIENT_ID = "client-1.apps.googleusercontent.com"
CALLBACK = "http://localhost:5173/auth/google/callback"
VERIFIER = "v" * 64


class GoogleStandIn:
    """Google's token and key endpoints, answering with tokens signed here."""

    def __init__(self) -> None:
        self.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.kid = "key-1"
        self.claims: dict[str, Any] = {}
        self.token_requests: list[dict[str, list[str]]] = []
        self.key_requests = 0

    def id_token(self, **overrides: Any) -> str:
        now = int(time.time())
        claims = {
            "iss": "https://accounts.google.com",
            "aud": CLIENT_ID,
            "sub": "google-123",
            "email": "lina@example.org",
            "email_verified": True,
            "name": "Lina",
            "nonce": "nonce-1",
            "iat": now,
            "exp": now + 3600,
        }
        claims.update(overrides)
        return jwt.encode(claims, self.private_key, algorithm="RS256", headers={"kid": self.kid})

    def jwks(self) -> dict[str, Any]:
        public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self.private_key.public_key()))
        public.update({"kid": self.kid, "use": "sig", "alg": "RS256"})
        return {"keys": [public]}

    def handler(self, request: httpx.Request) -> httpx.Response:
        if str(request.url) == TOKEN_URL:
            self.token_requests.append(parse_qs(request.content.decode()))
            return httpx.Response(
                200,
                json={
                    "access_token": "ya29.never-kept",
                    "id_token": self.id_token(**self.claims),
                    "token_type": "Bearer",
                    "expires_in": 3599,
                },
            )
        if str(request.url) == JWKS_URL:
            self.key_requests += 1
            return httpx.Response(200, json=self.jwks())
        return httpx.Response(404)


@pytest.fixture
def google() -> GoogleStandIn:
    return GoogleStandIn()


def _provider(google: GoogleStandIn, **kwargs: Any) -> OidcGoogleProvider:
    return OidcGoogleProvider(
        client_id=CLIENT_ID,
        client_secret="client-secret",
        timeout_seconds=5,
        transport=httpx.MockTransport(google.handler),
        **kwargs,
    )


async def _exchange(provider: OidcGoogleProvider) -> GoogleIdentity:
    return await provider.exchange(
        code="code-1", code_verifier=VERIFIER, redirect_uri=CALLBACK, nonce="nonce-1"
    )


def test_authorization_url_asks_google_for_identity_only(google: GoogleStandIn) -> None:
    url = _provider(google).authorization_url(
        state="state-1",
        nonce="nonce-1",
        code_challenge=code_challenge(VERIFIER),
        redirect_uri=CALLBACK,
    )

    parts = urlsplit(url)
    query = parse_qs(parts.query)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == AUTHORIZE_URL
    assert query["scope"] == ["openid email profile"]
    assert query["client_id"] == [CLIENT_ID]
    assert query["code_challenge"] == [code_challenge(VERIFIER)]
    assert query["code_challenge_method"] == ["S256"]
    assert query["access_type"] == ["online"]
    assert query["redirect_uri"] == [CALLBACK]
    assert "client_secret" not in query


async def test_a_good_code_returns_the_verified_identity(google: GoogleStandIn) -> None:
    provider = _provider(google)

    identity = await _exchange(provider)

    assert identity == GoogleIdentity(
        subject="google-123", email="lina@example.org", email_verified=True, name="Lina"
    )
    [form] = google.token_requests
    assert form["grant_type"] == ["authorization_code"]
    assert form["code_verifier"] == [VERIFIER]
    assert form["redirect_uri"] == [CALLBACK]


async def test_the_access_token_is_never_kept(google: GoogleStandIn) -> None:
    provider = _provider(google)

    await _exchange(provider)

    assert "ya29" not in repr(vars(provider))


@pytest.mark.parametrize("value", [True, "true"])
async def test_email_verified_is_read_in_both_forms(google: GoogleStandIn, value: object) -> None:
    google.claims = {"email_verified": value}

    assert (await _exchange(_provider(google))).email_verified is True


async def test_google_keys_are_cached(google: GoogleStandIn) -> None:
    provider = _provider(google)

    await _exchange(provider)
    await _exchange(provider)

    assert google.key_requests == 1


async def test_keys_are_fetched_again_after_an_hour_or_for_a_new_key(google: GoogleStandIn) -> None:
    now = [0.0]
    clock: Callable[[], float] = lambda: now[0]  # noqa: E731
    provider = _provider(google, monotonic=clock)
    await _exchange(provider)

    now[0] = 3601.0
    await _exchange(provider)
    google.kid = "key-2"  # Google rotated its keys
    await _exchange(provider)

    assert google.key_requests == 3


def test_the_factory_builds_it_with_a_client_id_and_secret() -> None:
    settings = Settings(
        database_url="postgresql+asyncpg://x:x@localhost/x",
        _env_file=None,
        google_sign_in_enabled=True,
        google_provider="google",
        google_client_id=CLIENT_ID,
        google_client_secret="client-secret",  # type: ignore[arg-type]
    )

    provider = build_google_provider(settings)

    assert isinstance(provider, OidcGoogleProvider)
    assert provider.name == "google"
