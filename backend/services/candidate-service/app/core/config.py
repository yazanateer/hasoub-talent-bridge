import math
import re
from datetime import timedelta
from functools import lru_cache

from pydantic import Field, field_validator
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
# File_View_Audit_Log page bounds (candidate-file-and-admin-notes, Requirement 10.2).
DEFAULT_AUDIT_LOG_PAGE_SIZE = 50
MAX_AUDIT_LOG_PAGE_SIZE = 100
# Local-development shared secret for identity-service's `/internal` API
# (one-on-one-scheduling). Refused at startup outside APP_ENV=dev.
DEV_INTERNAL_API_KEY = "local-dev-identity-internal-key"
# REMINDER_TRIGGER values (one-on-one-scheduling); a cloud trigger is added by
# infra-baseline (spec 12).
KNOWN_REMINDER_TRIGGERS = ("local", "disabled")
# Syntactic email check (local@domain.tld, no whitespace).
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class InternalApiKeyConfigError(RuntimeError):
    """IDENTITY_INTERNAL_API_KEY is unusable in this environment; the service must not start."""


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


def _clamp_page_size(size: int) -> int:
    return max(1, min(MAX_AUDIT_LOG_PAGE_SIZE, size))


def resolve_audit_page_size(raw: str | None, requested_limit: int | None = None) -> int:
    """The audit page size, always in 1..100.

    A requested ``limit`` wins and is clamped. Otherwise AUDIT_LOG_PAGE_SIZE is used:
    out of range clamps to the nearest bound; absent or non-numeric falls back to 50.
    """
    if requested_limit is not None:
        return _clamp_page_size(requested_limit)
    try:
        size = float(raw) if raw is not None else math.nan
    except ValueError:
        size = math.nan
    if math.isnan(size):
        return DEFAULT_AUDIT_LOG_PAGE_SIZE
    if math.isinf(size):
        return MAX_AUDIT_LOG_PAGE_SIZE if size > 0 else 1
    return _clamp_page_size(int(size))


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
    # Credential an internal caller presents on the AI_Notes_Contract
    # (X-Internal-Credential). No code default: absent or empty disables the contract.
    internal_ai_notes_token: str | None = None
    # Raw text, read through ``audit_page_size``.
    audit_log_page_size: str | None = None

    # one-on-one-scheduling. Raw text, read through
    # ``reminder_rules.resolve_reminder_lead``: an
    # invalid value falls back to 24 hours instead of failing startup (8.2).
    reminder_lead_time_minutes: str | None = None
    # Reminder trigger selection: `local` (in-process interval) or `disabled`.
    reminder_trigger: str = "local"
    reminder_poll_interval_seconds: int = Field(default=30, ge=1, le=120)
    reminder_batch_size: int = Field(default=50, ge=1, le=500)
    # ORGANIZER of every Calendar_Invitation.
    scheduling_organizer_email: str = "no-reply@hasoub.local"
    # Presented as X-Internal-Api-Key on identity-service's contact lookup.
    identity_internal_api_key: str = DEV_INTERNAL_API_KEY

    @field_validator("reminder_trigger")
    @classmethod
    def _known_reminder_trigger(cls, value: str) -> str:
        if value.strip().lower() not in KNOWN_REMINDER_TRIGGERS:
            raise ValueError(
                f"REMINDER_TRIGGER={value!r} is not known; "
                f"expected one of: {', '.join(KNOWN_REMINDER_TRIGGERS)}"
            )
        return value.strip().lower()

    @field_validator("scheduling_organizer_email")
    @classmethod
    def _organizer_email(cls, value: str) -> str:
        if not _EMAIL_RE.match(value.strip()):
            raise ValueError("SCHEDULING_ORGANIZER_EMAIL must be a valid email address")
        return value.strip()

    @property
    def cooling_period(self) -> timedelta:
        return resolve_cooling_period(self.cooling_period_days)

    @property
    def max_cv_file_size(self) -> int:
        return resolve_max_cv_file_size(self.max_cv_file_size_bytes)

    def audit_page_size(self, requested_limit: int | None = None) -> int:
        return resolve_audit_page_size(self.audit_log_page_size, requested_limit)


def check_internal_api_key(settings: Settings) -> None:
    """Refuse the local placeholder key outside dev (one-on-one-scheduling 15.8)."""
    if settings.app_env != "dev" and settings.identity_internal_api_key == DEV_INTERNAL_API_KEY:
        raise InternalApiKeyConfigError(
            "IDENTITY_INTERNAL_API_KEY must be set to a non-default value when APP_ENV is not 'dev'"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
