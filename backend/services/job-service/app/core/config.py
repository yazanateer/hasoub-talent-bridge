from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Upper bound on every peer request timeout (referrers-and-jobs 6.3, 15.4).
MAX_PEER_TIMEOUT_SECONDS = 10.0
# Local-development shared secrets. Only usable while APP_ENV=dev: create_app()
# refuses them in any other environment.
DEV_IDENTITY_INTERNAL_API_KEY = "local-dev-identity-internal-key"
DEV_JOB_INTERNAL_API_KEY = "local-dev-job-internal-key"
DEV_APPLICATION_INTERNAL_API_KEY = "local-dev-application-internal-key"
# EXPIRY_SWEEP_TRIGGER values; a cloud trigger is added by infra-baseline (spec 12).
KNOWN_EXPIRY_SWEEP_TRIGGERS = ("local", "disabled")
# REFERRAL_COUNT_SOURCE_KIND values; `http` is application-service's
# Referral_Count_Contract (applications-external-flow, spec 8).
KNOWN_REFERRAL_COUNT_SOURCE_KINDS = ("unavailable", "http")


class JobServiceConfigError(RuntimeError):
    """A job-service setting is unusable; the service must not start."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str
    app_env: str = "dev"
    service_name: str = "job-service"

    # identity-service contracts consumed by app/clients/identity.py: GET /auth/me
    # with the caller's bearer token, and /internal/v1/referrers/* with the key.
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

    # Expiry sweep (referrers-and-jobs 9.2).
    expiry_sweep_trigger: str = "local"
    expiry_sweep_interval_seconds: int = Field(default=300, gt=0)
    expiry_max_delay_minutes: int = Field(default=15, gt=0)
    expiry_sweep_batch_size: int = Field(default=100, gt=0)


def check_settings(settings: Settings) -> None:
    """Startup refusals: unknown selectors, an interval that would miss the maximum
    delay, and the placeholder internal keys outside dev."""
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
    if settings.expiry_sweep_interval_seconds > settings.expiry_max_delay_minutes * 60:
        raise JobServiceConfigError(
            "EXPIRY_SWEEP_INTERVAL_SECONDS must not exceed EXPIRY_MAX_DELAY_MINUTES * 60"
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
