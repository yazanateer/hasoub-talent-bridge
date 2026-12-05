"""External_Job_Feed settings (external-job-feed Requirements 4, 6, 7, 8, 12, 14, 26).

A plain pydantic model the service's ``Settings`` inherits, as it inherits
``EmailSettings``: every key is read from an environment variable and has a local
default. ``check_external_job_settings`` runs at start-up; a refusal names the
setting and never echoes its value (26.2).
"""

from urllib.parse import urlsplit

from pydantic import BaseModel, Field

# The longest timeout an Adapter request may be given (Requirement 4.5).
MAX_FETCH_TIMEOUT_SECONDS = 30.0
# At most this many redirects are followed (Requirement 4.4).
MAX_REDIRECTS = 3
# Outside APP_ENV=dev, a Source is read at most once an hour or less often (4.11).
MIN_INTERVAL_HOURS_OUTSIDE_DEV = 1.0
# The Normalization client implementations: `http` (ai-matching-service's
# /internal/v1/jobs/normalize) or `unavailable`, the code default (no AI service:
# every version stays Pending, so job-service runs standalone).
KNOWN_NORMALIZATION_CLIENT_KINDS = ("http", "unavailable")
DEV_JOB_NORMALIZATION_INTERNAL_API_KEY = "local-dev-job-normalization-key"


class ExternalJobSettingsError(RuntimeError):
    """An External_Job_Feed setting is unusable; the service must not start."""


class ExternalJobSettings(BaseModel):
    # Minimum time between two reads of one Source, scheduled or manual (4.10).
    external_job_min_interval_hours: float = Field(default=20.0, ge=0)
    # Consecutive successful reads a job must be absent from before it is Expired (14.2).
    external_job_missing_threshold: int = Field(default=2, ge=1)
    # A read returning fewer than this share of the previously Listed jobs is suspicious.
    external_job_suspicious_ratio: float = Field(default=0.5, gt=0, le=1)
    # Polite and safe fetching (4.5, 4.7).
    external_job_fetch_timeout_seconds: float = Field(
        default=10.0, gt=0, le=MAX_FETCH_TIMEOUT_SECONDS
    )
    external_job_max_response_bytes: int = Field(default=5_000_000, gt=0)
    external_job_max_requests_per_source: int = Field(default=20, gt=0)
    external_job_max_jobs_per_source: int = Field(default=2_000, gt=0)
    external_job_max_redirects: int = Field(default=MAX_REDIRECTS, ge=0, le=MAX_REDIRECTS)
    external_job_rate_limit_budget_seconds: float = Field(default=300.0, ge=0)
    # The User-Agent names the Platform and an HL contact address (4.6).
    external_job_user_agent: str = (
        "HasoubTalentBridge-JobFeed/1.0 (+mailto:jobs-feed@hasoublabs.example)"
    )
    # Stored source content per job, and how long it is kept after Rejected/Expired (8.3, 8.5).
    external_job_source_content_max_bytes: int = Field(default=200_000, gt=0)
    external_job_content_retention_days: int = Field(default=180, ge=1)
    # Expiry floor of a Linked_Job whose source states no closing date (14.6, 16.4).
    external_job_open_ended_expiry_days: int = Field(default=30, ge=1)
    # Duplicate_Flag thresholds on description similarity (12.2, 12.3).
    external_job_duplicate_strong_threshold: float = Field(default=0.85, gt=0, le=1)
    external_job_duplicate_possible_threshold: float = Field(default=0.5, gt=0, le=1)
    # Normalization concurrency per run (NFR 2.1) and automatic attempts (10.11).
    external_job_normalization_concurrency: int = Field(default=5, ge=1)
    external_job_normalization_max_attempts: int = Field(default=3, ge=1)
    # The HL_Admin "Run now" control (6.2, 6.3, 6.6). Off unless switched on.
    external_job_manual_trigger: bool = False
    # Recorded fixtures read by the `fixture` Provider (APP_ENV=dev only). `bundled`
    # means the set shipped with the service.
    external_job_fixtures_dir: str = "bundled"
    # ai-matching-service's Normalization contract (10.1, 22.1).
    job_normalization_client_kind: str = "unavailable"
    ai_matching_service_base_url: str = "http://localhost:8005"
    ai_matching_client_timeout_seconds: float = Field(default=10.0, gt=0, le=30)
    job_normalization_internal_api_key: str = DEV_JOB_NORMALIZATION_INTERNAL_API_KEY


def check_external_job_settings(settings: ExternalJobSettings, *, app_env: str) -> None:
    """Start-up refusals that a field constraint cannot express. Names, never values."""
    if (
        app_env != "dev"
        and settings.external_job_min_interval_hours < MIN_INTERVAL_HOURS_OUTSIDE_DEV
    ):
        raise ExternalJobSettingsError(
            "EXTERNAL_JOB_MIN_INTERVAL_HOURS must be at least 1 hour when APP_ENV is not 'dev'"
        )
    if (
        settings.external_job_duplicate_possible_threshold
        > settings.external_job_duplicate_strong_threshold
    ):
        raise ExternalJobSettingsError(
            "EXTERNAL_JOB_DUPLICATE_POSSIBLE_THRESHOLD must not exceed "
            "EXTERNAL_JOB_DUPLICATE_STRONG_THRESHOLD"
        )
    kind = settings.job_normalization_client_kind.strip().lower()
    if kind not in KNOWN_NORMALIZATION_CLIENT_KINDS:
        raise ExternalJobSettingsError(
            "JOB_NORMALIZATION_CLIENT_KIND is not known; expected one of: "
            + ", ".join(KNOWN_NORMALIZATION_CLIENT_KINDS)
        )
    url = urlsplit(settings.ai_matching_service_base_url)
    if url.scheme not in ("http", "https") or not url.netloc:
        raise ExternalJobSettingsError(
            "AI_MATCHING_SERVICE_BASE_URL must be an absolute http(s) URL"
        )
    if not settings.external_job_user_agent.strip():
        raise ExternalJobSettingsError("EXTERNAL_JOB_USER_AGENT must not be empty")
