"""A stand-in for Google, for local development and every test (google-sign-in 9.3).

It behaves like Google where the Platform can tell: the browser is sent to an
authorization page, comes back with a one-time ``code``, and ``exchange`` turns
that code into an identity only when the PKCE verifier, the nonce and the
redirect URI match what the attempt started with, and only before the code
expires. The code is a short JWT signed with a key derived from the service
secret, so it can never pass as an access token. No network, no Google account.

``mint_code`` is what the fake consent form (and a test) calls once a person has
typed the identity they want to sign in as.
"""

import hashlib
import hmac
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import jwt

from app.services.auth_provider.google import (
    GOOGLE_SCOPES,
    GoogleIdentity,
    GoogleRefused,
    code_challenge,
)

_ALGORITHM = "HS256"
_AUDIENCE = "fake-google-code"
_ISSUER = "fake-google"
CODE_TTL_SECONDS = 120


def _utcnow() -> datetime:
    return datetime.now(UTC)


class FakeGoogleProvider:
    name = "fake"

    def __init__(
        self,
        *,
        secret: str,
        authorize_url: str,
        code_ttl_seconds: int = CODE_TTL_SECONDS,
        clock: Callable[[], datetime] = _utcnow,
    ) -> None:
        # A key of its own: a fake code is never a valid access token, and back.
        self._key = hmac.new(secret.encode(), b"fake-google-code", hashlib.sha256).hexdigest()
        self._authorize_url = authorize_url
        self._ttl = timedelta(seconds=code_ttl_seconds)
        self._clock = clock

    def authorization_url(
        self, *, state: str, nonce: str, code_challenge: str, redirect_uri: str
    ) -> str:
        query = urlencode(
            {
                "response_type": "code",
                "scope": " ".join(GOOGLE_SCOPES),
                "state": state,
                "nonce": nonce,
                "code_challenge": code_challenge,
                "code_challenge_method": "S256",
                "redirect_uri": redirect_uri,
            }
        )
        return f"{self._authorize_url}?{query}"

    def mint_code(
        self,
        identity: GoogleIdentity,
        *,
        nonce: str,
        code_challenge: str,
        redirect_uri: str,
    ) -> str:
        """The one-time code the fake consent page hands back to the callback."""
        now = self._clock()
        claims = {
            "iss": _ISSUER,
            "aud": _AUDIENCE,
            "sub": identity.subject,
            "email": identity.email,
            "email_verified": identity.email_verified,
            "name": identity.name,
            "nonce": nonce,
            "cc": code_challenge,
            "redirect_uri": redirect_uri,
            "iat": int(now.timestamp()),
            "exp": int((now + self._ttl).timestamp()),
        }
        return jwt.encode(claims, self._key, algorithm=_ALGORITHM)

    async def exchange(
        self, *, code: str, code_verifier: str, redirect_uri: str, nonce: str
    ) -> GoogleIdentity:
        try:
            claims = jwt.decode(
                code,
                self._key,
                algorithms=[_ALGORITHM],
                audience=_AUDIENCE,
                issuer=_ISSUER,
                # Expiry is checked below against the provider's own clock.
                options={
                    "require": ["sub", "email", "nonce", "cc", "exp", "iat"],
                    "verify_exp": False,
                },
            )
        except jwt.PyJWTError as exc:
            raise GoogleRefused("invalid code") from exc
        if claims["exp"] < int(self._clock().timestamp()):
            raise GoogleRefused("expired code")
        checks = (
            hmac.compare_digest(str(claims["nonce"]), nonce),
            hmac.compare_digest(str(claims["cc"]), code_challenge(code_verifier)),
            claims.get("redirect_uri") == redirect_uri,
        )
        if not all(checks):
            raise GoogleRefused("code does not belong to this attempt")
        return GoogleIdentity(
            subject=str(claims["sub"]),
            email=str(claims["email"]),
            email_verified=claims.get("email_verified") is True,
            name=claims.get("name") or None,
        )
