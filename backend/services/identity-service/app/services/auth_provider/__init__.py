"""Auth provider selection.

``build_auth_provider`` is called once from ``create_app()``; the resulting
instance lives on ``app.state.auth_provider`` for the process lifetime.

Known implementations:

- ``local``: ``LocalAuthProvider`` (this spec).
- ``cognito``: ``CognitoAuthProvider`` in ``app/services/auth_provider/cognito.py``
  (infra-baseline 2.8). Users, passwords and role groups live in the Cognito user
  pool; access tokens stay identity's own, issued as locally. It needs
  ``COGNITO_USER_POOL_ID``, ``COGNITO_CLIENT_ID`` and ``CLOUD_REGION``, and is
  imported only when selected, so the local setup never loads boto3.

Provider SDKs (PyJWT, passlib, later boto3) are imported only inside this
package.
"""

from app.core.config import DEV_JWT_SECRET, Settings
from app.services.auth_provider.base import (
    AccessTokenClaims,
    AuthProvider,
    AuthProviderError,
    InvalidTokenError,
    TokenClaims,
)
from app.services.auth_provider.local import LocalAuthProvider

KNOWN_PROVIDERS = ("local", "cognito")

__all__ = [
    "KNOWN_PROVIDERS",
    "AccessTokenClaims",
    "AuthProvider",
    "AuthProviderConfigError",
    "AuthProviderError",
    "InvalidTokenError",
    "LocalAuthProvider",
    "TokenClaims",
    "build_auth_provider",
]


class AuthProviderConfigError(RuntimeError):
    """The auth-provider configuration is missing or invalid; the service must not start."""


def _token_provider(settings: Settings) -> LocalAuthProvider:
    # Access tokens are identity's own with every provider, so the secret rule is too.
    if settings.app_env != "dev" and settings.auth_jwt_secret == DEV_JWT_SECRET:
        raise AuthProviderConfigError(
            "AUTH_JWT_SECRET must be set to a non-default value when APP_ENV is not 'dev'"
        )
    return LocalAuthProvider(
        jwt_secret=settings.auth_jwt_secret,
        issuer=settings.auth_jwt_issuer,
        access_token_ttl_seconds=settings.auth_access_token_ttl_seconds,
    )


def build_auth_provider(settings: Settings) -> AuthProvider:
    name = settings.auth_provider.strip().lower()
    if name == "local":
        return _token_provider(settings)
    if name == "cognito":
        missing = [
            key
            for key, value in (
                ("COGNITO_USER_POOL_ID", settings.cognito_user_pool_id),
                ("COGNITO_CLIENT_ID", settings.cognito_client_id),
                ("CLOUD_REGION", settings.cloud_region),
            )
            if not value.strip()
        ]
        if missing:
            raise AuthProviderConfigError(
                f"AUTH_PROVIDER='cognito' needs {', '.join(missing)}; set it in the environment"
            )
        tokens = _token_provider(settings)
        # Imported here so the local setup never loads boto3 (infra-baseline 1.5).
        from app.services.auth_provider.cognito import CognitoAuthProvider

        return CognitoAuthProvider(
            user_pool_id=settings.cognito_user_pool_id,
            client_id=settings.cognito_client_id,
            region=settings.cloud_region,
            tokens=tokens,
        )
    raise AuthProviderConfigError(
        f"AUTH_PROVIDER={settings.auth_provider!r} is not a known auth provider; "
        f"expected one of: {', '.join(KNOWN_PROVIDERS)}"
    )
