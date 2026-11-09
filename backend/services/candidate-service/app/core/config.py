import math
from datetime import timedelta
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from shared.email.settings import EmailSettings

# Six months, the cooling period applied when COOLING_PERIOD_DAYS is absent or
# invalid (candidate-registration-and-review, Requirement 7).
DEFAULT_COOLING_PERIOD_DAYS = 180
# Upper bound on the identity-service request timeout (Requirement 10.5).
MAX_IDENTITY_TIMEOUT_SECONDS = 10.0
# Upper bound on the ai-matching-service request timeout (cv-upload-and-parsing 5.6).
MAX_AI_MATCHING_TIMEOUT_SECONDS = 30.0
# 10 MiB, the Maximum_File_Size applied when MAX_CV_FILE_SIZE_BYTES is absent or
# invalid (cv-upload-and-parsing, Requirement 2.2).
DEFAULT_MAX_CV_FILE_SIZE_BYTES = 10 * 1024 * 1024


def resolve_cooling_period(raw: str | None) -> timedelta:
    """Parse COOLING_PERIOD_DAYS; absent, non-numeric or negative falls back to the default."""
    try:
        days = float(raw) if raw is not None else math.nan
    except ValueError:
        days = math.nan
    if not math.isfinite(days) or days < 0:
        days = DEFAULT_COOLING_PERIOD_DAYS
    return timedelta(days=days)


def resolve_max_cv_file_size(raw: str | None) -> int:
    """Parse MAX_CV_FILE_SIZE_BYTES; absent, non-numeric or non-positive falls back."""
    try:
        size = int(raw) if raw is not None else 0
    except ValueError:
        size = 0
    return size if size > 0 else DEFAULT_MAX_CV_FILE_SIZE_BYTES


class Settings(BaseSettings, EmailSettings):
    # EMAIL_* keys (transactional-email) are inherited from EmailSettings.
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
    # Notification seam: `logging` (log the intent only) or `email` (the shared
    # Email_Capability). Validated by build_notifier at startup.
    notifier: str = "logging"

    # ai-matching-service parse contract consumed by app/clients/ai_matching.py.
    ai_matching_service_base_url: str = "http://localhost:8005"
    ai_matching_client_timeout_seconds: float = Field(
        default=15.0, gt=0, le=MAX_AI_MATCHING_TIMEOUT_SECONDS
    )
    # Signs the per-parse status-callback token ai-matching-service presents on
    # the internal callback endpoint. Local-only placeholder default.
    internal_callback_signing_key: str = "local-dev-callback-key"
    # Shared key ai-matching-service presents in the X-Internal-Key header on the
    # /internal/matching/* contract (matching-and-scoring). Local-only placeholder
    # default; infra-baseline replaces it with network policy and SSM.
    internal_service_key: str = "dev-internal-key"
    # Object_Storage_Interface selection; `local` is the only implementation until
    # infra-baseline adds `s3`.
    object_store_kind: str = "local"
    object_store_location: str = "./.var/cv-store"
    # Signs local presigned-style URLs. Local-only placeholder default.
    object_store_signing_key: str = "local-dev-signing-key"
    presigned_url_ttl_seconds: int = Field(default=300, gt=0)
    # Raw text, read through ``max_cv_file_size``.
    max_cv_file_size_bytes: str | None = None

    @property
    def cooling_period(self) -> timedelta:
        return resolve_cooling_period(self.cooling_period_days)

    @property
    def max_cv_file_size(self) -> int:
        return resolve_max_cv_file_size(self.max_cv_file_size_bytes)


@lru_cache
def get_settings() -> Settings:
    return Settings()
