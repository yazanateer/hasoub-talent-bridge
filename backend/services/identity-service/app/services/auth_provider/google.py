"""Google_Sign_In: the narrow interface to Google, and its selection (google-sign-in 9).

``GoogleIdentityProvider`` is the only seam through which identity-service talks
to Google (or to a stand-in). It turns Google's one-time ``code`` into a verified
``GoogleIdentity``; every decision about Accounts happens outside it. Like the
auth provider, it lives in this package so provider SDKs (PyJWT, and httpx for
Google itself) stay inside one boundary.

Implementations, chosen by ``GOOGLE_PROVIDER``:

- ``fake``: ``FakeGoogleProvider``, for local development and every test; refused
  outside ``APP_ENV=dev``.
- ``google``: ``OidcGoogleProvider``, Google's OpenID Connect endpoints.

The Cognito user pool's Google federation is not built: ``infra-baseline`` did
not include it, and Google sign-in is off in the cloud Environment.

Nothing here keeps a Google access or refresh token (5.3), and the only scopes
ever requested are ``openid email profile`` (5.1, 5.2).
"""

import base64
import hashlib
from dataclasses import dataclass
from typing import Protocol

from app.core.config import Settings

GOOGLE_SCOPES = ("openid", "email", "profile")
KNOWN_GOOGLE_PROVIDERS = ("fake", "google")
# Values in .env.example start with this and count as missing.
PLACEHOLDER_PREFIX = "replace-with-"
CALLBACK_PATH = "/auth/google/callback"
# Where the fake consent form is served, through the public API origin.
FAKE_AUTHORIZE_PATH = "/api/identity/auth/google/fake/authorize"


class GoogleConfigError(RuntimeError):
    """The Google_Sign_In configuration is unusable; the service must not start."""


class GoogleRefused(Exception):
    """Google's answer is not a valid, verified identity for this attempt."""


class GoogleUnavailable(Exception):
    """Google could not be reached or answered with an error (7.2)."""


@dataclass(frozen=True)
class GoogleIdentity:
    """Who the person is, as Google states it after they agree."""

    subject: str  # Google's stable account id ("sub")
    email: str
    email_verified: bool
    name: str | None = None


class GoogleIdentityProvider(Protocol):
    name: str

    def authorization_url(
        self, *, state: str, nonce: str, code_challenge: str, redirect_uri: str
    ) -> str:
        """Where to send the browser to ask Google for the identity scopes only."""
        ...

    async def exchange(
        self, *, code: str, code_verifier: str, redirect_uri: str, nonce: str
    ) -> GoogleIdentity:
        """The verified identity for ``code``; raises GoogleRefused or GoogleUnavailable."""
        ...


def code_challenge(code_verifier: str) -> str:
    """The PKCE S256 challenge of a verifier (RFC 7636)."""
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def redirect_uri(settings: Settings) -> str:
    """The callback registered with Google: the Frontend's callback page."""
    if settings.google_redirect_uri:
        return settings.google_redirect_uri
    return f"{settings.email_link_base_url.rstrip('/')}{CALLBACK_PATH}"


def build_google_provider(settings: Settings) -> GoogleIdentityProvider | None:
    """The configured provider, or None while Google_Sign_In is switched off (1.3, 9.1).

    Fails startup on an unknown provider, on ``fake`` outside dev (9.3) and on
    ``google`` without a client id or secret (9.5).
    """
    if not settings.google_sign_in_enabled:
        return None
    name = settings.google_provider.strip().lower()
    if name == "fake":
        if settings.app_env != "dev":
            raise GoogleConfigError("GOOGLE_PROVIDER=fake is allowed only while APP_ENV is 'dev'")
        from app.services.auth_provider.google_fake import FakeGoogleProvider

        return FakeGoogleProvider(
            secret=settings.auth_jwt_secret,
            authorize_url=f"{settings.email_link_base_url.rstrip('/')}{FAKE_AUTHORIZE_PATH}",
        )
    if name == "google":
        missing = [
            key
            for key, value in (
                ("GOOGLE_CLIENT_ID", settings.google_client_id),
                ("GOOGLE_CLIENT_SECRET", settings.google_client_secret.get_secret_value()),
            )
            if not value.strip() or value.strip().startswith(PLACEHOLDER_PREFIX)
        ]
        if missing:
            raise GoogleConfigError(f"GOOGLE_PROVIDER=google needs {', '.join(missing)}")
        from app.services.auth_provider.google_oidc import OidcGoogleProvider

        return OidcGoogleProvider(
            client_id=settings.google_client_id.strip(),
            client_secret=settings.google_client_secret.get_secret_value().strip(),
            timeout_seconds=settings.google_http_timeout_seconds,
        )
    raise GoogleConfigError(
        f"GOOGLE_PROVIDER={settings.google_provider!r} is not known; "
        f"expected one of: {', '.join(KNOWN_GOOGLE_PROVIDERS)}"
    )
