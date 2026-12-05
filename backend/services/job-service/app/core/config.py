from collections.abc import Mapping
from datetime import timedelta
from functools import lru_cache
from types import MappingProxyType
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from shared.config.placeholders import placeholder_credential, placeholder_refusal
from shared.email.settings import EmailSettings

from app.core.external_job_settings import (
    DEV_JOB_NORMALIZATION_INTERNAL_API_KEY,
    ExternalJobSettings,
    ExternalJobSettingsError,
    check_external_job_settings,
)

# Upper bound on every peer request timeout (referrers-and-jobs 6.3, 15.4).
MAX_PEER_TIMEOUT_SECONDS = 10.0
# Local-development shared secrets. Only usable while APP_ENV=dev: create_app()
# refuses them in any other environment.
DEV_IDENTITY_INTERNAL_API_KEY = "local-dev-identity-internal-key"
DEV_JOB_INTERNAL_API_KEY = "local-dev-job-internal-key"
DEV_APPLICATION_INTERNAL_API_KEY = "local-dev-application-internal-key"
# EXPIRY_SWEEP_TRIGGER values; `scheduled` leaves the sweep to the cloud scheduler and
# `python -m app.cli expiry-sweep-run` (infra-baseline 2.10).
KNOWN_EXPIRY_SWEEP_TRIGGERS = ("local", "disabled", "scheduled")
# REFERRAL_COUNT_SOURCE_KIND values; `http` is application-service's
# Referral_Count_Contract (applications-external-flow, spec 8).
KNOWN_REFERRAL_COUNT_SOURCE_KINDS = ("unavailable", "http")
# JOB_APPLICATION_COUNT_SOURCE_KIND values; `http` is application-service's
# Job_Application_Count_Contract (admin-dashboard-and-analytics).
KNOWN_JOB_APPLICATION_COUNT_SOURCE_KINDS = ("unavailable", "http")
# THREAD_NOTIFIER values: `logging` logs ids only; `email` sends through the
# shared Email_Capability (threads 16.1).
KNOWN_THREAD_NOTIFIERS = ("logging", "email")


# Notification_Window length bounds in minutes (threads Requirement 15.7).
DEFAULT_THREAD_WINDOW_MINUTES = 30
MIN_THREAD_WINDOW_MINUTES = 1
MAX_THREAD_WINDOW_MINUTES = 1440


class JobServiceConfigError(RuntimeError):
    """A job-service setting is unusable; the service must not start."""


def is_absolute_url(value: str | None) -> bool:
    """An http(s) URL with a host, e.g. ``http://localhost:5173``."""
    if not value or value != value.strip():
        return False
    parts = urlsplit(value)
    return parts.scheme in ("http", "https") and bool(parts.netloc)


def resolve_thread_window_minutes(raw: str | None) -> int:
    """THREAD_NOTIFICATION_WINDOW_MINUTES: absent means 30; otherwise a whole number 1..1440.

    The error names the setting and never echoes its value (threads 19.11).
    """
    if raw is None:
        return DEFAULT_THREAD_WINDOW_MINUTES
    text = raw.strip()
    if text.isdigit() and text.isascii():
        minutes = int(text)
        if MIN_THREAD_WINDOW_MINUTES <= minutes <= MAX_THREAD_WINDOW_MINUTES:
            return minutes
    raise JobServiceConfigError(
        "THREAD_NOTIFICATION_WINDOW_MINUTES must be a whole number of minutes from "
        f"{MIN_THREAD_WINDOW_MINUTES} to {MAX_THREAD_WINDOW_MINUTES}"
    )


def resolve_frontend_base_url(raw: str | None) -> str:
    """FRONTEND_BASE_URL: required, an absolute http(s) URL; returned without a trailing /."""
    if raw is None or not is_absolute_url(raw):
        raise JobServiceConfigError("FRONTEND_BASE_URL must be set to an absolute http(s) URL")
    return raw.rstrip("/")


class Settings(BaseSettings, EmailSettings, ExternalJobSettings):
    # EMAIL_* keys (transactional-email) are inherited from EmailSettings; the
    # External_Job_Feed keys (external-job-feed) from ExternalJobSettings.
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
    service_name: str = "job-service"

    # identity-service contracts consumed by app/clients/identity.py: GET /auth/me
    # with the caller's bearer token, and with the key /internal/v1/referrers/*,
    # /internal/v1/hl-recipients and /internal/accounts/{id}/contact (threads).
    identity_service_base_url: str = "http://localhost:8001"
    identity_client_timeout_seconds: float = Field(default=5.0, gt=0, le=MAX_PEER_TIMEOUT_SECONDS)
    identity_internal_api_key: str = DEV_IDENTITY_INTERNAL_API_KEY

    # candidate-service contract consumed by app/clients/candidate.py: GET /candidates/me.
    candidate_service_base_url: str = "http://localhost:8002"
    candidate_client_timeout_seconds: float = Field(default=5.0, gt=0, le=MAX_PEER_TIMEOUT_SECONDS)

    # Key other services present on this service's /internal/v1/jobs* (Job_Read_Contract).
    job_internal_api_key: str = DEV_JOB_INTERNAL_API_KEY

    # Referral_Count_Source: `unavailable` (default) or `http`, application-service's
    # Referral_Count_Contract consumed by app/clients/referral_counts.py.
    referral_count_source_kind: str = "unavailable"
    referral_count_timeout_seconds: float = Field(default=3.0, gt=0, le=MAX_PEER_TIMEOUT_SECONDS)
    application_service_base_url: str = "http://localhost:8004"
    application_internal_api_key: str = DEV_APPLICATION_INTERNAL_API_KEY

    # Public job board (public-job-board 4.5): requests per client address per
    # minute on /public/jobs*, and how many X-Forwarded-For hops to trust.
    public_jobs_rate_limit_per_minute: int = Field(default=120, gt=0)
    public_jobs_trusted_proxy_hops: int = Field(default=0, ge=0)

    # admin-dashboard-and-analytics. An Open job with no interest after this many
    # days, or expiring within this many days, needs attention (2.3, 2.4); "today"
    # is counted in BUSINESS_DAY_TIMEZONE. Interested and submitted counts come
    # from application-service's Job_Application_Count_Contract.
    dashboard_job_no_interest_days: int = Field(default=7, gt=0)
    dashboard_job_expiring_days: int = Field(default=7, gt=0)
    business_day_timezone: str = "Asia/Jerusalem"
    job_application_count_source_kind: str = "unavailable"
    job_application_count_timeout_seconds: float = Field(
        default=3.0, gt=0, le=MAX_PEER_TIMEOUT_SECONDS
    )

    # Expiry sweep (referrers-and-jobs 9.2).
    expiry_sweep_trigger: str = "local"
    expiry_sweep_interval_seconds: int = Field(default=300, gt=0)
    expiry_max_delay_minutes: int = Field(default=15, gt=0)
    expiry_sweep_batch_size: int = Field(default=100, gt=0)

    # threads. Raw text, validated by ``check_settings`` so an invalid value fails
    # startup naming the setting without echoing it (15.7, 16.11, 19.11).
    thread_notification_window_minutes: str | None = None
    # Frontend origin the Thread_Link in notification emails is built from (16.7).
    frontend_base_url: str | None = None
    # How thread notifications are delivered: `logging` or `email`.
    thread_notifier: str = "logging"

    @property
    def thread_window(self) -> timedelta:
        minutes = resolve_thread_window_minutes(self.thread_notification_window_minutes)
        return timedelta(minutes=minutes)

    @property
    def thread_link_base_url(self) -> str:
        return resolve_frontend_base_url(self.frontend_base_url)


def check_settings(settings: Settings) -> None:
    """Startup refusals: unknown selectors, an interval that would miss the maximum
    delay, and the placeholder internal keys outside dev."""
    check_placeholder_credentials(settings)
    trigger = settings.expiry_sweep_trigger.strip().lower()
    if trigger not in KNOWN_EXPIRY_SWEEP_TRIGGERS:
        raise JobServiceConfigError(
            f"EXPIRY_SWEEP_TRIGGER={settings.expiry_sweep_trigger!r} is not known; "
            f"expected one of: {', '.join(KNOWN_EXPIRY_SWEEP_TRIGGERS)}"
        )
    kind = settings.referral_count_source_kind.strip().lower()
    if kind not in KNOWN_REFERRAL_COUNT_SOURCE_KINDS:
        raise JobServiceConfigError(
            f"REFERRAL_COUNT_SOURCE_KIND={settings.referral_count_source_kind!r} is not known; "
            f"expected one of: {', '.join(KNOWN_REFERRAL_COUNT_SOURCE_KINDS)}"
        )
    counts_kind = settings.job_application_count_source_kind.strip().lower()
    if counts_kind not in KNOWN_JOB_APPLICATION_COUNT_SOURCE_KINDS:
        raise JobServiceConfigError(
            "JOB_APPLICATION_COUNT_SOURCE_KIND is not known; expected one of: "
            + ", ".join(KNOWN_JOB_APPLICATION_COUNT_SOURCE_KINDS)
        )
    try:
        ZoneInfo(settings.business_day_timezone.strip())
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise JobServiceConfigError(
            f"Unknown BUSINESS_DAY_TIMEZONE {settings.business_day_timezone!r}"
        ) from exc
    if settings.expiry_sweep_interval_seconds > settings.expiry_max_delay_minutes * 60:
        raise JobServiceConfigError(
            "EXPIRY_SWEEP_INTERVAL_SECONDS must not exceed EXPIRY_MAX_DELAY_MINUTES * 60"
        )
    if not is_absolute_url(settings.identity_service_base_url):
        raise JobServiceConfigError("IDENTITY_SERVICE_BASE_URL must be an absolute http(s) URL")
    resolve_thread_window_minutes(settings.thread_notification_window_minutes)
    resolve_frontend_base_url(settings.frontend_base_url)
    try:
        check_external_job_settings(settings, app_env=settings.app_env)
    except ExternalJobSettingsError as exc:
        raise JobServiceConfigError(str(exc)) from None
    if settings.thread_notifier.strip().lower() not in KNOWN_THREAD_NOTIFIERS:
        raise JobServiceConfigError(
            f"THREAD_NOTIFIER is not known; expected one of: {', '.join(KNOWN_THREAD_NOTIFIERS)}"
        )
    if settings.app_env != "dev":
        if settings.identity_internal_api_key == DEV_IDENTITY_INTERNAL_API_KEY:
            raise JobServiceConfigError(
                "IDENTITY_INTERNAL_API_KEY must be set to a non-default value "
                "when APP_ENV is not 'dev'"
            )
        if settings.job_internal_api_key == DEV_JOB_INTERNAL_API_KEY:
            raise JobServiceConfigError(
                "JOB_INTERNAL_API_KEY must be set to a non-default value when APP_ENV is not 'dev'"
            )
        if (
            kind == "http"
            and settings.application_internal_api_key == DEV_APPLICATION_INTERNAL_API_KEY
        ):
            raise JobServiceConfigError(
                "APPLICATION_INTERNAL_API_KEY must be set to a non-default value when "
                "APP_ENV is not 'dev' and REFERRAL_COUNT_SOURCE_KIND is 'http'"
            )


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
        "DATABASE_URL": frozenset({"postgresql+asyncpg://job_svc:changeme@localhost:5432/job"}),
        "IDENTITY_INTERNAL_API_KEY": frozenset({DEV_IDENTITY_INTERNAL_API_KEY}),
        "JOB_INTERNAL_API_KEY": frozenset({DEV_JOB_INTERNAL_API_KEY}),
        "APPLICATION_INTERNAL_API_KEY": frozenset({DEV_APPLICATION_INTERNAL_API_KEY}),
        "JOB_NORMALIZATION_INTERNAL_API_KEY": frozenset({DEV_JOB_NORMALIZATION_INTERNAL_API_KEY}),
    }
)


def credentials_in_use(settings: Settings) -> dict[str, str | None]:
    """The credentials this configuration uses, by setting name."""
    in_use: dict[str, str | None] = {
        "DATABASE_URL": settings.database_url,
        "IDENTITY_INTERNAL_API_KEY": settings.identity_internal_api_key,
        "JOB_INTERNAL_API_KEY": settings.job_internal_api_key,
    }
    kinds = (settings.referral_count_source_kind, settings.job_application_count_source_kind)
    if any(kind.strip().lower() == "http" for kind in kinds):
        in_use["APPLICATION_INTERNAL_API_KEY"] = settings.application_internal_api_key
    if settings.job_normalization_client_kind.strip().lower() == "http":
        in_use["JOB_NORMALIZATION_INTERNAL_API_KEY"] = settings.job_normalization_internal_api_key
    return in_use


def check_placeholder_credentials(settings: Settings) -> None:
    """Refuse a credential in use that still has its local example value outside dev."""
    name = placeholder_credential(
        settings.app_env, credentials_in_use(settings), PLACEHOLDER_CREDENTIALS
    )
    if name is not None:
        raise JobServiceConfigError(placeholder_refusal(name))
