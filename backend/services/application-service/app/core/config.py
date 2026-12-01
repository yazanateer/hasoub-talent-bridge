from collections.abc import Mapping
from functools import lru_cache
from types import MappingProxyType

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from shared.config.placeholders import placeholder_credential, placeholder_refusal
from shared.email.settings import EmailSettings

from app.services.nudges import Thresholds, validate_thresholds

# Upper bound on every peer request timeout (applications-external-flow 13.5).
MAX_PEER_TIMEOUT_SECONDS = 10.0
# Local-development shared secrets. Only usable while APP_ENV=dev: create_app()
# refuses them in any other environment (NFR 2.2).
DEV_IDENTITY_INTERNAL_API_KEY = "local-dev-identity-internal-key"
DEV_JOB_INTERNAL_API_KEY = "local-dev-job-internal-key"
DEV_CANDIDATE_INTERNAL_KEY = "dev-internal-key"
DEV_APPLICATION_INTERNAL_API_KEY = "local-dev-application-internal-key"
# Selector values. SWEEP_TRIGGER=scheduled leaves the sweep to the cloud scheduler and
# `python -m app.cli sweep-run` (infra-baseline 2.11).
KNOWN_SWEEP_TRIGGERS = ("local", "disabled", "scheduled")
KNOWN_QUEUE_KINDS = ("local", "sqs")
KNOWN_NOTIFIERS = ("logging", "email")


class ApplicationServiceConfigError(RuntimeError):
    """An application-service setting is unusable; the service must not start."""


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
    service_name: str = "application-service"

    # identity-service: GET /auth/me (caller's bearer token) and
    # GET /internal/accounts/{id}/contact (the key below).
    identity_service_base_url: str = "http://localhost:8001"
    identity_internal_api_key: str = DEV_IDENTITY_INTERNAL_API_KEY
    identity_client_timeout_seconds: float = Field(default=5.0, gt=0, le=MAX_PEER_TIMEOUT_SECONDS)

    # job-service Job_Read_Contract v1: /internal/v1/jobs*.
    job_service_base_url: str = "http://localhost:8003"
    job_internal_api_key: str = DEV_JOB_INTERNAL_API_KEY
    job_client_timeout_seconds: float = Field(default=5.0, gt=0, le=MAX_PEER_TIMEOUT_SECONDS)

    # candidate-service: GET /candidates/me (caller's bearer token) and
    # /internal/v1/applications/* (X-Internal-Key; equals its INTERNAL_SERVICE_KEY).
    candidate_service_base_url: str = "http://localhost:8002"
    candidate_internal_key: str = DEV_CANDIDATE_INTERNAL_KEY
    candidate_client_timeout_seconds: float = Field(default=5.0, gt=0, le=MAX_PEER_TIMEOUT_SECONDS)

    # Key job-service presents on this service's Referral_Count_Contract.
    application_internal_api_key: str = DEV_APPLICATION_INTERNAL_API_KEY

    # Nudge_Thresholds, in days from the start of a Nudge_Cycle (8.12).
    nudge_email_after_days: int = 7
    nudge_attention_after_days: int = 14
    stale_after_days: int = 30

    # Admin dashboard (admin-dashboard-and-analytics 2.1): an application in
    # Submitted, Interviewing or Offer with no status change for this many days
    # needs attention. Separate from the Submitted-only nudge threshold above.
    dashboard_application_attention_days: int = Field(default=14, gt=0)

    # Stale_Sweep and background work.
    sweep_trigger: str = "local"
    sweep_interval_seconds: int = Field(default=60, gt=0)
    sweep_batch_size: int = Field(default=100, gt=0)
    queue_kind: str = "local"
    # QUEUE_KIND=sqs only (infra-baseline 2.3): the work queue's URL, and the receives
    # before the dead-letter queue (the same number as its maxReceiveCount).
    queue_url: str = ""
    queue_max_attempts: int = Field(default=5, ge=1)
    notifier: str = "logging"
    nudge_email_max_attempts: int = Field(default=5, ge=1)
    placement_retry_seconds: int = Field(default=300, gt=0)

    @property
    def thresholds(self) -> Thresholds:
        return validate_thresholds(
            self.nudge_email_after_days, self.nudge_attention_after_days, self.stale_after_days
        )


def _check_selector(name: str, value: str, known: tuple[str, ...]) -> None:
    if value.strip().lower() not in known:
        raise ApplicationServiceConfigError(
            f"{name}={value!r} is not known; expected one of: {', '.join(known)}"
        )


def check_settings(settings: Settings) -> None:
    """Startup refusals: unknown selectors, invalid thresholds, and the
    placeholder internal keys outside dev."""
    check_placeholder_credentials(settings)
    _check_selector("SWEEP_TRIGGER", settings.sweep_trigger, KNOWN_SWEEP_TRIGGERS)
    _check_selector("QUEUE_KIND", settings.queue_kind, KNOWN_QUEUE_KINDS)
    _check_selector("NOTIFIER", settings.notifier, KNOWN_NOTIFIERS)
    if (
        settings.sweep_trigger.strip().lower() == "scheduled"
        and settings.queue_kind.strip().lower() == "local"
    ):
        # The scheduled run is its own process: work it put on an in-process queue
        # would die with it, and this service no longer sweeps, so no nudge email or
        # placement would ever be sent (infra-baseline 2.11).
        raise ApplicationServiceConfigError(
            "SWEEP_TRIGGER=scheduled needs QUEUE_KIND=sqs; with QUEUE_KIND=local the "
            "scheduled run's work would never be handled"
        )
    try:
        validate_thresholds(
            settings.nudge_email_after_days,
            settings.nudge_attention_after_days,
            settings.stale_after_days,
        )
    except ValueError as exc:
        raise ApplicationServiceConfigError(str(exc)) from exc
    if settings.app_env != "dev":
        defaults = (
            (
                "IDENTITY_INTERNAL_API_KEY",
                settings.identity_internal_api_key,
                DEV_IDENTITY_INTERNAL_API_KEY,
            ),
            ("JOB_INTERNAL_API_KEY", settings.job_internal_api_key, DEV_JOB_INTERNAL_API_KEY),
            ("CANDIDATE_INTERNAL_KEY", settings.candidate_internal_key, DEV_CANDIDATE_INTERNAL_KEY),
            (
                "APPLICATION_INTERNAL_API_KEY",
                settings.application_internal_api_key,
                DEV_APPLICATION_INTERNAL_API_KEY,
            ),
        )
        for name, value, default in defaults:
            if value == default:
                raise ApplicationServiceConfigError(
                    f"{name} must be set to a non-default value when APP_ENV is not 'dev'"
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
        "DATABASE_URL": frozenset(
            {"postgresql+asyncpg://application_svc:changeme@localhost:5432/application"}
        ),
        "IDENTITY_INTERNAL_API_KEY": frozenset({DEV_IDENTITY_INTERNAL_API_KEY}),
        "JOB_INTERNAL_API_KEY": frozenset({DEV_JOB_INTERNAL_API_KEY}),
        "CANDIDATE_INTERNAL_KEY": frozenset({DEV_CANDIDATE_INTERNAL_KEY}),
        "APPLICATION_INTERNAL_API_KEY": frozenset({DEV_APPLICATION_INTERNAL_API_KEY}),
    }
)


def credentials_in_use(settings: Settings) -> dict[str, str | None]:
    """The credentials this configuration uses, by setting name."""
    return {
        "DATABASE_URL": settings.database_url,
        "IDENTITY_INTERNAL_API_KEY": settings.identity_internal_api_key,
        "JOB_INTERNAL_API_KEY": settings.job_internal_api_key,
        "CANDIDATE_INTERNAL_KEY": settings.candidate_internal_key,
        "APPLICATION_INTERNAL_API_KEY": settings.application_internal_api_key,
    }


def check_placeholder_credentials(settings: Settings) -> None:
    """Refuse a credential in use that still has its local example value outside dev."""
    name = placeholder_credential(
        settings.app_env, credentials_in_use(settings), PLACEHOLDER_CREDENTIALS
    )
    if name is not None:
        raise ApplicationServiceConfigError(placeholder_refusal(name))
