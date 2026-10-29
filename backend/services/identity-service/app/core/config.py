from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict
from shared.email.settings import EmailSettings

# Local-development signing secret. Only usable while APP_ENV=dev: the provider
# factory refuses to start with it in any other environment.
DEV_JWT_SECRET = "dev-only-insecure-jwt-secret-change-me"


class Settings(BaseSettings, EmailSettings):
    # EMAIL_* keys (transactional-email) are inherited from EmailSettings.
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str
    app_env: str = "dev"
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

    # Token delivery seam: `logging` (dev token reveal) or `email` (the shared
    # Email_Capability). Validated by build_token_notifier at startup.
    token_notifier: str = "logging"

    # Seed admin credentials, read only by `python -m app.cli seed-admin`.
    seed_admin_email: str | None = None
    seed_admin_password: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
