"""Auth provider selection.

``build_auth_provider`` is called once from ``create_app()``; the resulting
instance lives on ``app.state.auth_provider`` for the process lifetime.

Known implementations:

- ``local``: ``LocalAuthProvider`` (this spec).
- ``cognito``: reserved slot for ``CognitoAuthProvider`` in
  ``app/services/auth_provider/cognito.py``, created by ``infra-baseline``
  (spec 12). It will verify Cognito JWTs against the pool's JWKS and map Cognito
  groups to roles through the same ``ROLE_GROUP_MAP``. Selecting it before then
  fails at startup.

Provider SDKs (PyJWT, passlib, later boto3) are imported only inside this
package.
"""

from app.core.config import DEV_JWT_SECRET, Settings
from app.services.auth_provider.base import (
    AccessTokenClaims,
    AuthProvider,
    InvalidTokenError,
    TokenClaims,
)
from app.services.auth_provider.local import LocalAuthProvider

KNOWN_PROVIDERS = ("local",)

__all__ = [
    "KNOWN_PROVIDERS",
    "AccessTokenClaims",
    "AuthProvider",
    "AuthProviderConfigError",
    "InvalidTokenError",
    "LocalAuthProvider",
    "TokenClaims",
    "build_auth_provider",
]


class AuthProviderConfigError(RuntimeError):
    """The auth-provider configuration is missing or invalid; the service must not start."""


def build_auth_provider(settings: Settings) -> AuthProvider:
    name = settings.auth_provider.strip().lower()
    if name == "local":
        if settings.app_env != "dev" and settings.auth_jwt_secret == DEV_JWT_SECRET:
            raise AuthProviderConfigError(
                "AUTH_JWT_SECRET must be set to a non-default value when APP_ENV is not 'dev'"
            )
        return LocalAuthProvider(
            jwt_secret=settings.auth_jwt_secret,
            issuer=settings.auth_jwt_issuer,
            access_token_ttl_seconds=settings.auth_access_token_ttl_seconds,
        )
    raise AuthProviderConfigError(
        f"AUTH_PROVIDER={settings.auth_provider!r} is not a known auth provider; "
        f"expected one of: {', '.join(KNOWN_PROVIDERS)}"
    )
