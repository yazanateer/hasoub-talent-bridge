import math
import re
from collections.abc import Mapping
from datetime import timedelta
from functools import lru_cache
from types import MappingProxyType
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from shared.config.placeholders import placeholder_credential, placeholder_refusal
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
# Local-development key presented on application-service's /internal/v1/* contracts.
DEV_APPLICATION_INTERNAL_API_KEY = "local-dev-application-internal-key"
# CANDIDATE_ACTIVITY_SOURCE_KIND values (admin-dashboard-and-analytics 2.2).
CANDIDATE_ACTIVITY_SOURCE_KINDS = ("unavailable", "http")
# Upper bound on the application-service request timeout.
MAX_APPLICATION_TIMEOUT_SECONDS = 10.0
# REMINDER_TRIGGER values (one-on-one-scheduling); `scheduled` leaves the runs to the
# cloud scheduler and `python -m app.cli reminders-run` (infra-baseline 2.9).
KNOWN_REMINDER_TRIGGERS = ("local", "disabled", "scheduled")
# Syntactic email check (local@domain.tld, no whitespace).
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# Notification_Window length bounds in minutes (threads Requirement 15.7).
DEFAULT_THREAD_WINDOW_MINUTES = 30
MIN_THREAD_WINDOW_MINUTES = 1
MAX_THREAD_WINDOW_MINUTES = 1440


class ThreadSettingsError(RuntimeError):
    """A thread setting is missing or invalid; the service must not start (threads 19.11).

    The message names the setting and never contains its value.
    """


def is_absolute_url(value: str | None) -> bool:
    """An http(s) URL with a host, e.g. ``http://localhost:5173``."""
    if not value or value != value.strip():
        return False
    parts = urlsplit(value)
    return parts.scheme in ("http", "https") and bool(parts.netloc)


def resolve_thread_window_minutes(raw: str | None) -> int:
    """THREAD_NOTIFICATION_WINDOW_MINUTES: absent means 30; otherwise a whole number 1..1440."""
    if raw is None:
        return DEFAULT_THREAD_WINDOW_MINUTES
    text = raw.strip()
    if text.isdigit() and text.isascii():
        minutes = int(text)
        if MIN_THREAD_WINDOW_MINUTES <= minutes <= MAX_THREAD_WINDOW_MINUTES:
            return minutes
    raise ThreadSettingsError(
        "THREAD_NOTIFICATION_WINDOW_MINUTES must be a whole number of minutes from "
        f"{MIN_THREAD_WINDOW_MINUTES} to {MAX_THREAD_WINDOW_MINUTES}"
    )


def resolve_frontend_base_url(raw: str | None) -> str:
    """FRONTEND_BASE_URL: required, an absolute http(s) URL; returned without a trailing /."""
    if not is_absolute_url(raw):
        raise ThreadSettingsError("FRONTEND_BASE_URL must be set to an absolute http(s) URL")
    assert raw is not None
    return raw.rstrip("/")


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
    # OBJECT_STORE_KIND=s3 only: the private CV bucket (infra-baseline 2.2). The region
    # is CLOUD_REGION, inherited with the email settings.
    object_store_bucket: str = ""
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
    # Presented as X-Internal-Api-Key on identity-service's contact lookup and its
    # HL recipients contract (threads).
    identity_internal_api_key: str = DEV_INTERNAL_API_KEY

    # threads. Raw text, validated by ``check_thread_settings`` at startup so an
    # invalid value fails naming the setting and never echoing the value (19.11).
    thread_notification_window_minutes: str | None = None
    # Frontend origin the Thread_Link in notification emails is built from (16.7).
    frontend_base_url: str | None = None

    # admin-dashboard-and-analytics. An Approved_Active Candidate with no activity
    # for this many days needs attention (2.2); "today", the Today panel and the
    # months of the analytics are counted in BUSINESS_DAY_TIMEZONE (3.1, 6.3).
    dashboard_candidate_inactive_days: int = Field(default=14, gt=0)
    business_day_timezone: str = "Asia/Jerusalem"
    # Candidate_Activity_Source: `unavailable` (default) or `http`, application-
    # service's Candidate_Activity_Contract consumed by app/clients/application_activity.py.
    candidate_activity_source_kind: str = "unavailable"
    candidate_activity_timeout_seconds: float = Field(
        default=3.0, gt=0, le=MAX_APPLICATION_TIMEOUT_SECONDS
    )
    application_service_base_url: str = "http://localhost:8004"
    application_internal_api_key: str = DEV_APPLICATION_INTERNAL_API_KEY

    @field_validator("business_day_timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        # Fails at start-up, never on the first request (admin-dashboard design).
        try:
            ZoneInfo(value.strip())
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"Unknown BUSINESS_DAY_TIMEZONE {value!r}") from exc
        return value.strip()

    @field_validator("candidate_activity_source_kind")
    @classmethod
    def _known_activity_source(cls, value: str) -> str:
        name = value.strip().lower()
        if name not in CANDIDATE_ACTIVITY_SOURCE_KINDS:
            raise ValueError(
                f"CANDIDATE_ACTIVITY_SOURCE_KIND={value!r} is not known; "
                f"expected one of: {', '.join(CANDIDATE_ACTIVITY_SOURCE_KINDS)}"
            )
        return name

    @property
    def business_tz(self) -> ZoneInfo:
        return ZoneInfo(self.business_day_timezone)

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

    @property
    def thread_window(self) -> timedelta:
        return timedelta(
            minutes=resolve_thread_window_minutes(self.thread_notification_window_minutes)
        )

    @property
    def thread_link_base_url(self) -> str:
        return resolve_frontend_base_url(self.frontend_base_url)


def check_internal_api_key(settings: Settings) -> None:
    """Refuse the local placeholder key outside dev (one-on-one-scheduling 15.8)."""
    if settings.app_env != "dev" and settings.identity_internal_api_key == DEV_INTERNAL_API_KEY:
        raise InternalApiKeyConfigError(
            "IDENTITY_INTERNAL_API_KEY must be set to a non-default value when APP_ENV is not 'dev'"
        )


def check_thread_settings(settings: Settings) -> None:
    """Refuse to start on a missing or invalid thread setting (threads 15.7, 16.11, 19.11)."""
    if not is_absolute_url(settings.identity_service_base_url):
        raise ThreadSettingsError("IDENTITY_SERVICE_BASE_URL must be an absolute http(s) URL")
    resolve_thread_window_minutes(settings.thread_notification_window_minutes)
    resolve_frontend_base_url(settings.frontend_base_url)


@lru_cache
def get_settings() -> Settings:
    return Settings()


# --- infra-baseline 2.12 (requirement 5.5) ---------------------------------------------
# Every Service_Credential this service reads, with the values that only belong on a
# developer's machine: its .env.example value and its code default. Outside
# APP_ENV=dev a credential in use that still holds one stops start-up, naming the
# setting (tests/core/test_placeholder_credentials.py keeps this list and
# .env.example in step).
PLACEHOLDER_CREDENTIALS: Mapping[str, frozenset[str]] = MappingProxyType(
    {
        "DATABASE_URL": frozenset(
            {"postgresql+asyncpg://candidate_svc:changeme@localhost:5432/candidate"}
        ),
        "INTERNAL_CALLBACK_SIGNING_KEY": frozenset({"local-dev-callback-key"}),
        "INTERNAL_SERVICE_KEY": frozenset({"dev-internal-key"}),
        "OBJECT_STORE_SIGNING_KEY": frozenset({"local-dev-signing-key"}),
        "INTERNAL_AI_NOTES_TOKEN": frozenset({"local-dev-ai-notes-token"}),
        "IDENTITY_INTERNAL_API_KEY": frozenset({DEV_INTERNAL_API_KEY}),
        "APPLICATION_INTERNAL_API_KEY": frozenset({DEV_APPLICATION_INTERNAL_API_KEY}),
    }
)


def credentials_in_use(settings: Settings) -> dict[str, str | None]:
    """The credentials this configuration uses, by setting name."""
    in_use: dict[str, str | None] = {
        "DATABASE_URL": settings.database_url,
        "INTERNAL_CALLBACK_SIGNING_KEY": settings.internal_callback_signing_key,
        "INTERNAL_SERVICE_KEY": settings.internal_service_key,
        "INTERNAL_AI_NOTES_TOKEN": settings.internal_ai_notes_token,
        "IDENTITY_INTERNAL_API_KEY": settings.identity_internal_api_key,
    }
    # Signs the local store's URLs only; S3 presigns with the task role.
    if settings.object_store_kind.strip().lower() == "local":
        in_use["OBJECT_STORE_SIGNING_KEY"] = settings.object_store_signing_key
    if settings.candidate_activity_source_kind == "http":
        in_use["APPLICATION_INTERNAL_API_KEY"] = settings.application_internal_api_key
    return in_use


def check_placeholder_credentials(settings: Settings) -> None:
    """Refuse a credential in use that still has its local example value outside dev."""
    name = placeholder_credential(
        settings.app_env, credentials_in_use(settings), PLACEHOLDER_CREDENTIALS
    )
    if name is not None:
        raise InternalApiKeyConfigError(placeholder_refusal(name))
