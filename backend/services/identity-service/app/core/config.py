from collections.abc import Mapping
from functools import lru_cache
from types import MappingProxyType

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from shared.config.placeholders import placeholder_credential, placeholder_refusal
from shared.email.settings import EmailSettings

# Local-development signing secret. Only usable while APP_ENV=dev: the provider
# factory refuses to start with it in any other environment.
DEV_JWT_SECRET = "dev-only-insecure-jwt-secret-change-me"
# Local-development shared secret for the service-to-service `/internal` API.
# Only usable while APP_ENV=dev: create_app() refuses it in any other environment.
DEV_INTERNAL_API_KEY = "local-dev-identity-internal-key"


class InternalApiKeyConfigError(RuntimeError):
    """IDENTITY_INTERNAL_API_KEY is unusable in this environment; the service must not start."""


class Settings(BaseSettings, EmailSettings):
    # EMAIL_* keys (transactional-email) are inherited from EmailSettings.
    # hide_input_in_errors: a settings error must not echo the values it was given,
    # which hold the Service_Credentials (requirement 5.4).
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True
    )

    database_url: str
    app_env: str = "dev"
    # The commit this process runs, set by the image build; /health/live reports it
    # (infra-baseline 1.1). Empty outside a build, reported as "local".
    git_sha: str = ""
    # Error tracking (Sentry). "disabled" sends nothing (infra-baseline 1.3).
    sentry_dsn: str = "disabled"
    service_name: str = "identity-service"

    # Auth provider selection and local-provider settings (auth-and-roles).
    # Every key has a default so its absence never blocks local development;
    # AUTH_PROVIDER is validated by the provider factory at startup.
    auth_provider: str = "local"
    auth_jwt_secret: str = DEV_JWT_SECRET
    auth_jwt_issuer: str = "identity-service"
    auth_access_token_ttl_seconds: int = 900
    auth_refresh_token_enabled: bool = True
    auth_refresh_token_ttl_seconds: int = 1_209_600
    auth_verification_token_ttl_seconds: int = 86_400
    auth_reset_token_ttl_seconds: int = 3_600
    auth_password_min_length: int = 12
    # AUTH_PROVIDER=cognito only (infra-baseline 2.8): the user pool and its app
    # client (no client secret; ADMIN_USER_PASSWORD_AUTH allowed). The region is
    # CLOUD_REGION. No credential: the task role grants the pool's admin calls.
    cognito_user_pool_id: str = ""
    cognito_client_id: str = ""

    # Token delivery seam: `logging` (dev token reveal) or `email` (the shared
    # Email_Capability). Validated by build_token_notifier at startup.
    token_notifier: str = "logging"

    # Shared secret other services present as X-Internal-Api-Key on `/internal`
    # (one-on-one-scheduling). `/internal` must never be routed publicly.
    identity_internal_api_key: str = DEV_INTERNAL_API_KEY

    # Google_Sign_In (google-sign-in). Off by default; `fake` is the local
    # stand-in for Google and is refused outside dev. Validated at startup by
    # build_google_provider.
    google_sign_in_enabled: bool = False
    google_provider: str = "fake"
    google_client_id: str = ""
    google_client_secret: SecretStr = SecretStr("")
    # Defaults to EMAIL_LINK_BASE_URL + /auth/google/callback.
    google_redirect_uri: str | None = None
    google_attempt_ttl_seconds: int = Field(default=600, ge=60, le=3600)
    google_http_timeout_seconds: float = Field(default=5.0, gt=0, le=30)
    # Open Question defaults: link to an Active Account with the same verified
    # email, and let an existing HL_Admin use Google.
    google_auto_link: bool = True
    google_admin_allowed: bool = True

    # Seed admin credentials, read only by `python -m app.cli seed-admin`.
    seed_admin_email: str | None = None
    seed_admin_password: str | None = None


def check_internal_api_key(settings: Settings) -> None:
    """Refuse the local placeholder key outside dev (one-on-one-scheduling 15.8)."""
    if settings.app_env != "dev" and settings.identity_internal_api_key == DEV_INTERNAL_API_KEY:
        raise InternalApiKeyConfigError(
            "IDENTITY_INTERNAL_API_KEY must be set to a non-default value when APP_ENV is not 'dev'"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()


class PlaceholderCredentialError(RuntimeError):
    """A credential still has its local example value outside dev (infra-baseline 2.12)."""


# --- infra-baseline 2.12 (requirement 5.5) ---------------------------------------------
# Every Service_Credential this service reads, with the values that only belong on a
# developer's machine: its .env.example value and its code default. Outside
# APP_ENV=dev a credential in use that still holds one stops start-up, naming the
# setting (tests/core/test_placeholder_credentials.py keeps this list and
# .env.example in step).
PLACEHOLDER_CREDENTIALS: Mapping[str, frozenset[str]] = MappingProxyType(
    {
        "DATABASE_URL": frozenset(
            {"postgresql+asyncpg://identity_svc:changeme@localhost:5432/identity"}
        ),
        "AUTH_JWT_SECRET": frozenset({DEV_JWT_SECRET, "replace-with-a-long-random-secret"}),
        "IDENTITY_INTERNAL_API_KEY": frozenset({DEV_INTERNAL_API_KEY}),
        "GOOGLE_CLIENT_SECRET": frozenset({"replace-with-your-google-client-secret"}),
        "SEED_ADMIN_PASSWORD": frozenset({"demo-local-only-2026"}),
    }
)


def credentials_in_use(settings: Settings) -> dict[str, str | None]:
    """The credentials this configuration uses, by setting name."""
    in_use: dict[str, str | None] = {
        "DATABASE_URL": settings.database_url,
        "AUTH_JWT_SECRET": settings.auth_jwt_secret,
        "IDENTITY_INTERNAL_API_KEY": settings.identity_internal_api_key,
        # Read by `python -m app.cli seed-admin`, and only when set.
        "SEED_ADMIN_PASSWORD": settings.seed_admin_password,
    }
    if settings.google_sign_in_enabled and settings.google_provider.strip().lower() == "google":
        in_use["GOOGLE_CLIENT_SECRET"] = settings.google_client_secret.get_secret_value()
    return in_use


def check_placeholder_credentials(settings: Settings) -> None:
    """Refuse a credential in use that still has its local example value outside dev."""
    name = placeholder_credential(
        settings.app_env, credentials_in_use(settings), PLACEHOLDER_CREDENTIALS
    )
    if name is not None:
        raise PlaceholderCredentialError(placeholder_refusal(name))
