import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import time
from functools import lru_cache
from types import MappingProxyType
from typing import Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from shared.config.placeholders import placeholder_credential, placeholder_refusal
from shared.email.settings import EmailSettings

# Minimum characters of directly extracted text before OCR_Fallback is skipped,
# applied when OCR_SUFFICIENCY_THRESHOLD is absent or invalid
# (cv-upload-and-parsing, Requirement 4.2).
DEFAULT_OCR_SUFFICIENCY_THRESHOLD = 40


def resolve_ocr_sufficiency_threshold(raw: str | None) -> int:
    """Parse OCR_SUFFICIENCY_THRESHOLD; absent, non-numeric or non-positive falls back."""
    try:
        threshold = int(raw) if raw is not None else 0
    except ValueError:
        threshold = 0
    return threshold if threshold > 0 else DEFAULT_OCR_SUFFICIENCY_THRESHOLD


# Supported values of the matching-and-scoring selection keys. An unknown value
# stops the process at startup with a message naming these (Requirement 8.6).
# `bedrock` embeddings: infra-baseline 2.6.
JOB_SOURCE_KINDS = ("fixture", "http")
NOTES_SOURCE_KINDS = ("none", "http")
EMBEDDING_CLIENT_KINDS = ("local", "bedrock")

# JOB_ALERT_RUN_TIME: two-digit hours and minutes, 00:00 to 23:59 (job-alerts 2.4).
_HH_MM = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d")


def _require_kind(key: str, value: str, supported: tuple[str, ...]) -> str:
    if value not in supported:
        names = ", ".join(repr(kind) for kind in supported)
        raise ValueError(f"Unknown {key} {value!r}; supported: {names}")
    return value


@dataclass(frozen=True)
class BandThresholds:
    """Score floors of the Recommended and Possible_Fit bands (Requirement 1.2).

    A score at or above ``recommended_min`` is Recommended, at or above
    ``possible_min`` Possible_Fit, anything lower Stretch. Bands are a sort order,
    never a gate. The floors must satisfy ``0 <= possible < recommended <= 100`` so
    the three bands are never empty or overlapping.
    """

    recommended_min: int
    possible_min: int

    def __post_init__(self) -> None:
        if not 0 <= self.possible_min < self.recommended_min <= 100:
            raise ValueError(
                "Band thresholds must satisfy 0 <= BAND_POSSIBLE_MIN < BAND_RECOMMENDED_MIN "
                f"<= 100; got BAND_POSSIBLE_MIN={self.possible_min}, "
                f"BAND_RECOMMENDED_MIN={self.recommended_min}"
            )


class Settings(BaseSettings, EmailSettings):
    # EMAIL_* keys (transactional-email) are inherited from EmailSettings; the
    # Job_Alert email uses them (job-alerts 3.5).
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
    service_name: str = "ai-matching-service"

    # candidate-service contract consumed by app/clients/candidate.py (status
    # callback and Original_File fetch). Every key has a local default so its
    # absence never blocks local development.
    candidate_service_base_url: str = "http://localhost:8002"
    candidate_client_timeout_seconds: float = Field(default=15.0, gt=0, le=30)
    # Background_Queue_Interface selection; `local` until infra-baseline adds `sqs`.
    queue_kind: str = "local"
    # QUEUE_KIND=sqs only (infra-baseline 2.4): the Parse_Job and match-task queues, and
    # the receives before the dead-letter queue (the same number as maxReceiveCount).
    queue_url: str = ""
    match_queue_url: str = ""
    queue_max_attempts: int = Field(default=5, ge=1)
    # Model_Client_Interface selection: `stub` or `bedrock` (infra-baseline 2.5).
    model_client_kind: str = "stub"
    # MODEL_CLIENT_KIND=bedrock only: the Bedrock model ids. The small one extracts and
    # routes; the large one words explanations, guidance and Answers.
    bedrock_model_small: str = ""
    bedrock_model_large: str = ""
    # Raw text, read through ``ocr_threshold``.
    ocr_sufficiency_threshold: str | None = None

    # --- matching-and-scoring ---------------------------------------------------
    # identity-service session resolution for the match, guidance and search routes.
    identity_service_base_url: str = "http://localhost:8001"
    identity_client_timeout_seconds: float = Field(default=5.0, gt=0, le=10)
    # Shared key presented in X-Internal-Key on /internal/* in both directions.
    # Local-only placeholder default; infra-baseline replaces it with SSM.
    internal_service_key: str = "dev-internal-key"
    # external-job-feed: the key job-service presents as X-Internal-Api-Key on
    # POST /internal/v1/jobs/normalize. Separate from INTERNAL_SERVICE_KEY, so
    # job-service holds no candidate-service credential. Local-only placeholder.
    job_normalization_internal_api_key: str = "local-dev-job-normalization-key"
    # Job source: `fixture` serves invented jobs from job_fixture_path; `http` reads
    # job-service's Job_Read_Contract v1.
    job_source_kind: str = "fixture"
    job_service_base_url: str = "http://localhost:8003"
    # Credential sent as X-Internal-Api-Key on job-service's /internal/v1/jobs; must equal
    # job-service's JOB_INTERNAL_API_KEY. Local-only placeholder, replaced by SSM later.
    job_service_internal_api_key: str = "local-dev-job-internal-key"
    job_fixture_path: str = "app/fixtures/jobs.json"
    # AI-usable notes source: `none` skips the call; `http` consumes
    # candidate-file-and-admin-notes' AI_Notes_Contract.
    notes_source_kind: str = "none"
    # Credential presented as X-Internal-Credential on the AI_Notes_Contract; must
    # equal candidate-service's INTERNAL_AI_NOTES_TOKEN. No code default: required
    # when notes_source_kind is `http`.
    internal_ai_notes_token: str | None = None
    # Embedding_Client selection and the vector width every embedding must have.
    embedding_client_kind: str = "local"
    embedding_dimension: int = Field(default=1024, gt=0)
    # EMBEDDING_CLIENT_KIND=bedrock only: the Bedrock embedding model id (Cohere Embed
    # Multilingual v3, 1024 dimensions; infra-baseline 2.6).
    bedrock_embedding_model: str = ""
    # Band floors, read through ``band_thresholds``.
    band_recommended_min: int = 70
    band_possible_min: int = 50
    # Reconcile cadence in seconds; 0 disables the periodic reconcile.
    match_reconcile_interval_seconds: int = Field(default=300, ge=0)
    match_max_attempts: int = Field(default=3, ge=1)
    # Cosine-similarity floor below which a rank-intent search answers "no match".
    search_min_similarity: float = Field(default=0.25, ge=0, le=1)
    search_page_size_max: int = Field(default=100, ge=1)

    # --- skill-gap-insights -----------------------------------------------------
    # Smallest Candidate count Community_Insights shows exactly; a count from 1 up
    # to one below it leaves the service only as "below threshold" (4.4).
    insights_small_group_threshold: int = Field(default=5, ge=1, le=100)

    # --- ai-help-assistant ------------------------------------------------------
    # The Assistant answers a signed-in user's Questions from data that user may
    # already see (ai-help-assistant design). `false` hides it and rejects Questions.
    assistant_enabled: bool = True
    # Questions per account per local day (Asia/Jerusalem), and per Question length.
    assistant_daily_limit: int = Field(default=20, ge=1, le=500)
    assistant_question_max_chars: int = Field(default=500, ge=20, le=2000)
    # Bounds per model call and per source call made for one Question.
    assistant_model_timeout_seconds: float = Field(default=20.0, ge=1, le=60)
    assistant_source_timeout_seconds: float = Field(default=5.0, gt=0, le=30)
    # Keeping conversations is not built yet (optional task group 6); until then the
    # setting must stay false so no Question or Answer is ever stored.
    assistant_keep_conversations: bool = False
    assistant_retention_days: int = Field(default=30, ge=1, le=365)
    # application-service public contract read by the Assistant's sources.
    application_service_base_url: str = "http://localhost:8004"

    # --- job-alerts (design "Configuration") ---------------------------------------
    # Master switch: the alert dispatcher is idle while false.
    job_alerts_enabled: bool = False
    # Local time of the daily Alert_Run, HH:MM (2.4).
    job_alert_run_time: str = "09:00"
    # Zone in which a day and the run time are counted (2.1, 2.4).
    business_day_timezone: str = "Asia/Jerusalem"
    # Jobs listed in one Job_Alert; the rest are counted (2.5).
    job_alert_max_jobs: int = Field(default=10, ge=1, le=50)
    job_alert_send_concurrency: int = Field(default=10, ge=1, le=100)
    # HMAC key of the Stop_Link token; no code default, required while enabled.
    job_alert_link_secret: str | None = None
    job_alert_link_ttl_days: int = Field(default=90, ge=1, le=365)
    # EMAIL_LINK_BASE_URL, the frontend origin for links in the email, comes from
    # EmailSettings, as in the other services.
    # Keys for the applied-jobs contract and the identity contact read.
    application_service_internal_api_key: str | None = None
    identity_internal_api_key: str | None = None

    @field_validator("job_source_kind")
    @classmethod
    def _known_job_source(cls, value: str) -> str:
        return _require_kind("JOB_SOURCE_KIND", value, JOB_SOURCE_KINDS)

    @field_validator("notes_source_kind")
    @classmethod
    def _known_notes_source(cls, value: str) -> str:
        return _require_kind("NOTES_SOURCE_KIND", value, NOTES_SOURCE_KINDS)

    @field_validator("embedding_client_kind")
    @classmethod
    def _known_embedding_client(cls, value: str) -> str:
        return _require_kind("EMBEDDING_CLIENT_KIND", value, EMBEDDING_CLIENT_KINDS)

    @model_validator(mode="after")
    def _notes_credential_present(self) -> Self:
        if self.notes_source_kind == "http" and not self.internal_ai_notes_token:
            raise ValueError("NOTES_SOURCE_KIND 'http' requires INTERNAL_AI_NOTES_TOKEN")
        return self

    @field_validator("assistant_keep_conversations")
    @classmethod
    def _keeping_not_built(cls, value: bool) -> bool:
        if value:
            raise ValueError(
                "ASSISTANT_KEEP_CONVERSATIONS=true is not supported yet: keeping "
                "conversations is ai-help-assistant task group 6"
            )
        return value

    @field_validator("job_alert_run_time")
    @classmethod
    def _run_time_is_hh_mm(cls, value: str) -> str:
        if not _HH_MM.fullmatch(value):
            raise ValueError(f"JOB_ALERT_RUN_TIME must be HH:MM (00:00 to 23:59); got {value!r}")
        return value

    @field_validator("business_day_timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"Unknown BUSINESS_DAY_TIMEZONE {value!r}") from exc
        return value

    @model_validator(mode="after")
    def _link_secret_while_enabled(self) -> Self:
        if self.job_alerts_enabled and not (self.job_alert_link_secret or "").strip():
            raise ValueError("JOB_ALERTS_ENABLED=true requires JOB_ALERT_LINK_SECRET")
        return self

    @model_validator(mode="after")
    def _no_placeholder_credentials(self) -> Self:
        # Outside APP_ENV=dev, a credential in use still holding its local example
        # value stops start-up, naming the setting (infra-baseline 2.12).
        check_placeholder_credentials(self)
        return self

    @model_validator(mode="after")
    def _valid_band_thresholds(self) -> Self:
        # Building the value object applies its ordering rule at startup.
        BandThresholds(
            recommended_min=self.band_recommended_min, possible_min=self.band_possible_min
        )
        return self

    @property
    def ocr_threshold(self) -> int:
        return resolve_ocr_sufficiency_threshold(self.ocr_sufficiency_threshold)

    @property
    def job_alert_run_clock(self) -> time:
        hours, minutes = self.job_alert_run_time.split(":")
        return time(int(hours), int(minutes))

    @property
    def business_timezone(self) -> ZoneInfo:
        return ZoneInfo(self.business_day_timezone)

    @property
    def band_thresholds(self) -> BandThresholds:
        return BandThresholds(
            recommended_min=self.band_recommended_min, possible_min=self.band_possible_min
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
            {"postgresql+asyncpg://ai_matching_svc:changeme@localhost:5432/ai_matching"}
        ),
        "INTERNAL_SERVICE_KEY": frozenset({"dev-internal-key"}),
        "JOB_SERVICE_INTERNAL_API_KEY": frozenset({"local-dev-job-internal-key"}),
        "INTERNAL_AI_NOTES_TOKEN": frozenset({"local-dev-ai-notes-token"}),
        "JOB_ALERT_LINK_SECRET": frozenset({"local-dev-job-alert-link-secret"}),
        "APPLICATION_SERVICE_INTERNAL_API_KEY": frozenset({"local-dev-application-internal-key"}),
        "IDENTITY_INTERNAL_API_KEY": frozenset({"local-dev-identity-internal-key"}),
        "JOB_NORMALIZATION_INTERNAL_API_KEY": frozenset({"local-dev-job-normalization-key"}),
    }
)


def credentials_in_use(settings: Settings) -> dict[str, str | None]:
    """The credentials this configuration uses, by setting name."""
    in_use: dict[str, str | None] = {
        "DATABASE_URL": settings.database_url,
        "INTERNAL_SERVICE_KEY": settings.internal_service_key,
        "APPLICATION_SERVICE_INTERNAL_API_KEY": settings.application_service_internal_api_key,
        "IDENTITY_INTERNAL_API_KEY": settings.identity_internal_api_key,
        "JOB_NORMALIZATION_INTERNAL_API_KEY": settings.job_normalization_internal_api_key,
    }
    if settings.job_source_kind.strip().lower() == "http":
        in_use["JOB_SERVICE_INTERNAL_API_KEY"] = settings.job_service_internal_api_key
    if settings.notes_source_kind.strip().lower() == "http":
        in_use["INTERNAL_AI_NOTES_TOKEN"] = settings.internal_ai_notes_token
    if settings.job_alerts_enabled:
        in_use["JOB_ALERT_LINK_SECRET"] = settings.job_alert_link_secret
    return in_use


def check_placeholder_credentials(settings: Settings) -> None:
    """Refuse a credential in use that still has its local example value outside dev."""
    name = placeholder_credential(
        settings.app_env, credentials_in_use(settings), PLACEHOLDER_CREDENTIALS
    )
    if name is not None:
        raise ValueError(placeholder_refusal(name))
