"""Google itself, through OpenID Connect (google-sign-in task 1.2).

The browser is sent to Google's authorization endpoint with the identity scopes
only, PKCE (S256), a ``state`` and a ``nonce``. ``exchange`` posts the one-time
code and the PKCE verifier to Google's token endpoint, takes only the ID token
from the answer and verifies it: signed by one of Google's published keys,
issued by Google, for this client, not expired, and carrying this attempt's
nonce. The access token Google also returns is never read, kept or logged (5.3).

Google's keys are fetched with the same HTTP client and cached for an hour; an
unknown key id triggers one refresh, as Google rotates keys.
"""

import hmac
import time
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt

from app.services.auth_provider.google import (
    GOOGLE_SCOPES,
    GoogleIdentity,
    GoogleRefused,
    GoogleUnavailable,
)

AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
ISSUERS = ("https://accounts.google.com", "accounts.google.com")
JWKS_TTL_SECONDS = 3600
# Tolerated clock difference with Google when checking "exp" and "iat".
CLOCK_SKEW_SECONDS = 60


class OidcGoogleProvider:
    name = "google"

    def __init__(
        self,
        *,
        client_id: str,
        client_secret: str,
        timeout_seconds: float,
        transport: httpx.AsyncBaseTransport | None = None,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._timeout = timeout_seconds
        # Tests pass an httpx.MockTransport; production uses the default transport.
        self._transport = transport
        self._monotonic = monotonic
        self._keys: dict[str, jwt.PyJWK] = {}
        self._keys_fetched_at: float | None = None

    def authorization_url(
        self, *, state: str, nonce: str, code_challenge: str, redirect_uri: str
    ) -> str:
        query = urlencode(
            {
                "client_id": self._client_id,
                "redirect_uri": redirect_uri,
                "response_type": "code",
                "scope": " ".join(GOOGLE_SCOPES),
                "state": state,
                "nonce": nonce,
                "code_challenge": code_challenge,
                "code_challenge_method": "S256",
                # No refresh token is ever asked for; the person picks the account.
                "access_type": "online",
                "prompt": "select_account",
            }
        )
        return f"{AUTHORIZE_URL}?{query}"

    async def exchange(
        self, *, code: str, code_verifier: str, redirect_uri: str, nonce: str
    ) -> GoogleIdentity:
        answer = await self._post_token(
            {
                "grant_type": "authorization_code",
                "code": code,
                "code_verifier": code_verifier,
                "redirect_uri": redirect_uri,
                "client_id": self._client_id,
                "client_secret": self._client_secret,
            }
        )
        id_token = answer.get("id_token")
        if not isinstance(id_token, str) or not id_token:
            raise GoogleRefused("no ID token")
        claims = await self._verify(id_token)
        if not hmac.compare_digest(str(claims.get("nonce", "")), nonce):
            raise GoogleRefused("nonce does not match")
        email = claims.get("email")
        if not isinstance(email, str) or not email:
            raise GoogleRefused("no email")
        name = claims.get("name")
        return GoogleIdentity(
            subject=str(claims["sub"]),
            email=email,
            # Google sends a boolean; older tokens carried the string "true".
            email_verified=claims.get("email_verified") in (True, "true"),
            name=name if isinstance(name, str) and name else None,
        )

    # --- HTTP -------------------------------------------------------------------------

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=self._timeout, transport=self._transport)

    async def _post_token(self, form: Mapping[str, str]) -> dict[str, Any]:
        try:
            async with self._client() as client:
                response = await client.post(TOKEN_URL, data=dict(form))
        except httpx.HTTPError as exc:
            raise GoogleUnavailable("token endpoint unreachable") from exc
        if response.status_code >= 500:
            raise GoogleUnavailable(f"token endpoint answered {response.status_code}")
        if response.status_code != 200:
            # invalid_grant and the like: a used, expired or foreign code.
            raise GoogleRefused(f"token endpoint refused the code ({response.status_code})")
        try:
            body = response.json()
        except ValueError as exc:
            raise GoogleUnavailable("token endpoint answered without JSON") from exc
        if not isinstance(body, dict):
            raise GoogleUnavailable("token endpoint answered an unexpected shape")
        return body

    async def _fetch_keys(self) -> None:
        try:
            async with self._client() as client:
                response = await client.get(JWKS_URL)
            response.raise_for_status()
            key_set = jwt.PyJWKSet.from_dict(response.json())
        except (httpx.HTTPError, ValueError, jwt.PyJWKSetError) as exc:
            raise GoogleUnavailable("Google's signing keys are unavailable") from exc
        self._keys = {key.key_id: key for key in key_set.keys if key.key_id}
        self._keys_fetched_at = self._monotonic()

    async def _key(self, key_id: str) -> jwt.PyJWK:
        stale = (
            self._keys_fetched_at is None
            or self._monotonic() - self._keys_fetched_at > JWKS_TTL_SECONDS
        )
        if stale or key_id not in self._keys:
            await self._fetch_keys()
        key = self._keys.get(key_id)
        if key is None:
            raise GoogleRefused("ID token signed with an unknown key")
        return key

    async def _verify(self, id_token: str) -> dict[str, Any]:
        try:
            header = jwt.get_unverified_header(id_token)
        except jwt.PyJWTError as exc:
            raise GoogleRefused("malformed ID token") from exc
        key_id = header.get("kid")
        if not isinstance(key_id, str):
            raise GoogleRefused("ID token without a key id")
        key = await self._key(key_id)
        try:
            claims: dict[str, Any] = jwt.decode(
                id_token,
                key,
                algorithms=["RS256"],
                audience=self._client_id,
                issuer=ISSUERS,
                leeway=CLOCK_SKEW_SECONDS,
                options={"require": ["iss", "aud", "sub", "exp", "iat"]},
            )
        except jwt.PyJWTError as exc:
            raise GoogleRefused("ID token rejected") from exc
        return claims
