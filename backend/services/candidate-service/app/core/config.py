import math
from datetime import timedelta
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Six months, the cooling period applied when COOLING_PERIOD_DAYS is absent or
# invalid (candidate-registration-and-review, Requirement 7).
DEFAULT_COOLING_PERIOD_DAYS = 180
# Upper bound on the identity-service request timeout (Requirement 10.5).
MAX_IDENTITY_TIMEOUT_SECONDS = 10.0


def resolve_cooling_period(raw: str | None) -> timedelta:
    """Parse COOLING_PERIOD_DAYS; absent, non-numeric or negative falls back to the default."""
    try:
        days = float(raw) if raw is not None else math.nan
    except ValueError:
        days = math.nan
    if not math.isfinite(days) or days < 0:
        days = DEFAULT_COOLING_PERIOD_DAYS
    return timedelta(days=days)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str
    app_env: str = "dev"
    service_name: str = "candidate-service"

    # identity-service contract consumed by app/clients/identity.py. Every key has
    # a local default so its absence never blocks local development.
    identity_service_base_url: str = "http://localhost:8001"
    identity_client_timeout_seconds: float = Field(
        default=5.0, gt=0, le=MAX_IDENTITY_TIMEOUT_SECONDS
    )
    # Kept as raw text so an invalid value falls back to the default instead of
    # failing startup; read it through ``cooling_period``.
    cooling_period_days: str | None = None
    # Notification seam implementation; `logging` is the only one until spec 3.
    notifier: str = "logging"

    @property
    def cooling_period(self) -> timedelta:
        return resolve_cooling_period(self.cooling_period_days)


@lru_cache
def get_settings() -> Settings:
    return Settings()
