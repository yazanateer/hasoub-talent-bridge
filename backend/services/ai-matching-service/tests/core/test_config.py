from datetime import time
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from app.core.config import BandThresholds, Settings, resolve_ocr_sufficiency_threshold


def test_settings_fail_fast_when_database_url_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    # Settings also reads ./.env; run from an empty directory so a local .env
    # cannot supply the key.
    monkeypatch.chdir(tmp_path)

    with pytest.raises(ValidationError) as exc_info:
        Settings()

    missing = [error["loc"] for error in exc_info.value.errors() if error["type"] == "missing"]
    assert ("database_url",) in missing


def test_settings_defaults_identify_ai_matching_service(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy")
    monkeypatch.delenv("SERVICE_NAME", raising=False)

    assert Settings().service_name == "ai-matching-service"


@pytest.mark.parametrize(
    ("raw", "expected"), [(None, 40), ("", 40), ("abc", 40), ("0", 40), ("-5", 40), ("120", 120)]
)
def test_ocr_threshold_falls_back_to_a_positive_default(raw: str | None, expected: int) -> None:
    assert resolve_ocr_sufficiency_threshold(raw) == expected


# --- matching-and-scoring (tasks 2.1 to 2.3) -----------------------------------

MATCHING_KEYS = (
    "IDENTITY_SERVICE_BASE_URL",
    "IDENTITY_CLIENT_TIMEOUT_SECONDS",
    "INTERNAL_SERVICE_KEY",
    "JOB_SOURCE_KIND",
    "JOB_SERVICE_BASE_URL",
    "JOB_FIXTURE_PATH",
    "NOTES_SOURCE_KIND",
    "EMBEDDING_CLIENT_KIND",
    "EMBEDDING_DIMENSION",
    "BAND_RECOMMENDED_MIN",
    "BAND_POSSIBLE_MIN",
    "MATCH_RECONCILE_INTERVAL_SECONDS",
    "MATCH_MAX_ATTEMPTS",
    "SEARCH_MIN_SIMILARITY",
    "SEARCH_PAGE_SIZE_MAX",
    "INSIGHTS_SMALL_GROUP_THRESHOLD",
)


@pytest.fixture
def bare_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> pytest.MonkeyPatch:
    """Only DATABASE_URL set, no matching key, and no local .env in reach."""
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy")
    for key in (*MATCHING_KEYS, "INTERNAL_AI_NOTES_TOKEN"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.chdir(tmp_path)
    return monkeypatch


def _messages(exc: ValidationError) -> str:
    return " | ".join(str(error["msg"]) for error in exc.errors())


def test_matching_defaults_load_with_no_env(bare_env: pytest.MonkeyPatch) -> None:
    settings = Settings()

    assert settings.identity_service_base_url == "http://localhost:8001"
    assert settings.identity_client_timeout_seconds == 5
    assert settings.internal_service_key == "dev-internal-key"
    assert settings.job_source_kind == "fixture"
    assert settings.job_service_base_url == "http://localhost:8003"
    assert settings.job_fixture_path == "app/fixtures/jobs.json"
    assert settings.notes_source_kind == "none"
    assert settings.embedding_client_kind == "local"
    assert settings.embedding_dimension == 1024
    assert settings.band_thresholds == BandThresholds(recommended_min=70, possible_min=50)
    assert settings.match_reconcile_interval_seconds == 300
    assert settings.match_max_attempts == 3
    assert settings.search_min_similarity == 0.25
    assert settings.search_page_size_max == 100


def test_every_matching_key_is_read_from_the_environment(bare_env: pytest.MonkeyPatch) -> None:
    values = {
        "IDENTITY_SERVICE_BASE_URL": "http://identity.test",
        "IDENTITY_CLIENT_TIMEOUT_SECONDS": "10",
        "INTERNAL_SERVICE_KEY": "per-env-key",
        "JOB_SOURCE_KIND": "http",
        "JOB_SERVICE_BASE_URL": "http://jobs.test",
        "JOB_FIXTURE_PATH": "other/jobs.json",
        "NOTES_SOURCE_KIND": "http",
        "EMBEDDING_CLIENT_KIND": "local",
        "EMBEDDING_DIMENSION": "256",
        "BAND_RECOMMENDED_MIN": "80",
        "BAND_POSSIBLE_MIN": "60",
        "MATCH_RECONCILE_INTERVAL_SECONDS": "0",
        "MATCH_MAX_ATTEMPTS": "5",
        "SEARCH_MIN_SIMILARITY": "0.4",
        "SEARCH_PAGE_SIZE_MAX": "50",
        "INSIGHTS_SMALL_GROUP_THRESHOLD": "10",
    }
    assert set(values) == set(MATCHING_KEYS)
    for key, value in values.items():
        bare_env.setenv(key, value)
    # NOTES_SOURCE_KIND=http needs its credential (task 5.3).
    bare_env.setenv("INTERNAL_AI_NOTES_TOKEN", "per-env-notes-token")

    settings = Settings()

    assert settings.identity_service_base_url == "http://identity.test"
    assert settings.identity_client_timeout_seconds == 10
    assert settings.internal_service_key == "per-env-key"
    assert (settings.job_source_kind, settings.notes_source_kind) == ("http", "http")
    assert settings.job_service_base_url == "http://jobs.test"
    assert settings.job_fixture_path == "other/jobs.json"
    assert settings.embedding_dimension == 256
    assert settings.band_thresholds == BandThresholds(recommended_min=80, possible_min=60)
    assert settings.match_reconcile_interval_seconds == 0  # 0 disables the reconcile
    assert settings.match_max_attempts == 5
    assert settings.search_min_similarity == 0.4
    assert settings.search_page_size_max == 50
    assert settings.insights_small_group_threshold == 10


@pytest.mark.parametrize(
    ("key", "supported"),
    [
        ("JOB_SOURCE_KIND", "'fixture', 'http'"),
        ("NOTES_SOURCE_KIND", "'none', 'http'"),
        ("EMBEDDING_CLIENT_KIND", "'local', 'bedrock'"),
    ],
)
def test_unknown_kind_stops_startup_naming_the_supported_values(
    bare_env: pytest.MonkeyPatch, key: str, supported: str
) -> None:
    bare_env.setenv(key, "kafka")

    with pytest.raises(ValidationError) as exc_info:
        Settings()

    message = _messages(exc_info.value)
    assert f"Unknown {key} 'kafka'" in message
    assert f"supported: {supported}" in message


def test_bedrock_embeddings_are_accepted_and_need_their_model(
    bare_env: pytest.MonkeyPatch,
) -> None:
    """infra-baseline 2.6 replaces the earlier refusal: `bedrock` is a known kind, and
    building the client without BEDROCK_EMBEDDING_MODEL fails startup naming it."""
    from app.services.embeddings import build_embedding_client

    bare_env.setenv("EMBEDDING_CLIENT_KIND", "bedrock")
    bare_env.setenv("CLOUD_REGION", "eu-central-1")

    settings = Settings()

    assert settings.embedding_client_kind == "bedrock"
    with pytest.raises(ValueError, match="BEDROCK_EMBEDDING_MODEL"):
        build_embedding_client(settings)


@pytest.mark.parametrize(
    ("recommended", "possible"),
    [("50", "70"), ("70", "70"), ("101", "50"), ("70", "-1"), ("0", "0")],
)
def test_invalid_band_ordering_stops_startup(
    bare_env: pytest.MonkeyPatch, recommended: str, possible: str
) -> None:
    bare_env.setenv("BAND_RECOMMENDED_MIN", recommended)
    bare_env.setenv("BAND_POSSIBLE_MIN", possible)

    with pytest.raises(ValidationError) as exc_info:
        Settings()

    message = _messages(exc_info.value)
    assert "0 <= BAND_POSSIBLE_MIN < BAND_RECOMMENDED_MIN <= 100" in message
    assert f"BAND_POSSIBLE_MIN={possible}" in message
    assert f"BAND_RECOMMENDED_MIN={recommended}" in message


@pytest.mark.parametrize(("recommended", "possible"), [(70, 50), (100, 0), (1, 0), (100, 99)])
def test_band_thresholds_accept_a_strict_ordering(recommended: int, possible: int) -> None:
    thresholds = BandThresholds(recommended_min=recommended, possible_min=possible)

    assert (thresholds.recommended_min, thresholds.possible_min) == (recommended, possible)


@pytest.mark.parametrize(("recommended", "possible"), [(50, 50), (40, 60), (101, 50), (70, -1)])
def test_band_thresholds_reject_everything_else(recommended: int, possible: int) -> None:
    with pytest.raises(ValueError, match="BAND_POSSIBLE_MIN < BAND_RECOMMENDED_MIN"):
        BandThresholds(recommended_min=recommended, possible_min=possible)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("IDENTITY_CLIENT_TIMEOUT_SECONDS", "0"),
        ("IDENTITY_CLIENT_TIMEOUT_SECONDS", "11"),
        ("EMBEDDING_DIMENSION", "0"),
        ("MATCH_RECONCILE_INTERVAL_SECONDS", "-1"),
        ("MATCH_MAX_ATTEMPTS", "0"),
        ("SEARCH_MIN_SIMILARITY", "1.5"),
        ("SEARCH_MIN_SIMILARITY", "-0.1"),
        ("SEARCH_PAGE_SIZE_MAX", "0"),
        ("INSIGHTS_SMALL_GROUP_THRESHOLD", "0"),
        ("INSIGHTS_SMALL_GROUP_THRESHOLD", "101"),
    ],
)
def test_out_of_range_numbers_stop_startup(
    bare_env: pytest.MonkeyPatch, key: str, value: str
) -> None:
    bare_env.setenv(key, value)

    with pytest.raises(ValidationError) as exc_info:
        Settings()

    assert (key.lower(),) in [error["loc"] for error in exc_info.value.errors()]


def test_env_example_documents_every_matching_key_with_its_default(
    bare_env: pytest.MonkeyPatch,
) -> None:
    example = Path(__file__).resolve().parents[2] / ".env.example"
    documented = dict(
        line.split("=", 1)
        for line in example.read_text().splitlines()
        if line and not line.startswith("#") and "=" in line
    )
    settings = Settings()

    # Documented for the full local demo instead of the code default
    # (ui-integration-and-demo-readiness 4.5, design B.5 A8); the comment above
    # each names the default as the standalone value.
    demo_values = {
        "MATCH_RECONCILE_INTERVAL_SECONDS": "30",
        "JOB_SOURCE_KIND": "http",
        "NOTES_SOURCE_KIND": "http",
    }

    for key in MATCHING_KEYS:
        assert key in documented, f"{key} is missing from .env.example"
        if key in demo_values:
            assert documented[key] == demo_values[key], key
            continue
        default = getattr(settings, key.lower())
        assert (
            float(documented[key]) == default
            if isinstance(default, int | float)
            else (documented[key] == default)
        ), key


def test_notes_credential_has_no_code_default(bare_env: pytest.MonkeyPatch) -> None:
    assert Settings().internal_ai_notes_token is None


@pytest.mark.parametrize("token", [None, ""])
def test_http_notes_source_without_its_credential_stops_startup(
    bare_env: pytest.MonkeyPatch, token: str | None
) -> None:
    bare_env.setenv("NOTES_SOURCE_KIND", "http")
    if token is not None:
        bare_env.setenv("INTERNAL_AI_NOTES_TOKEN", token)

    with pytest.raises(ValidationError) as exc_info:
        Settings()

    assert "NOTES_SOURCE_KIND 'http' requires INTERNAL_AI_NOTES_TOKEN" in _messages(exc_info.value)


def test_http_notes_source_with_its_credential_loads(bare_env: pytest.MonkeyPatch) -> None:
    bare_env.setenv("NOTES_SOURCE_KIND", "http")
    bare_env.setenv("INTERNAL_AI_NOTES_TOKEN", "shared-notes-token")

    settings = Settings()

    assert settings.notes_source_kind == "http"
    assert settings.internal_ai_notes_token == "shared-notes-token"


def test_env_example_documents_the_notes_credential() -> None:
    example = (Path(__file__).resolve().parents[2] / ".env.example").read_text()

    assert "\nINTERNAL_AI_NOTES_TOKEN=" in example


# --- ai-help-assistant (task 1.1, tested in 1.3) ----------------------------------

ASSISTANT_DB = "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy"


def test_assistant_defaults() -> None:
    settings = Settings(database_url=ASSISTANT_DB)

    assert settings.assistant_enabled is True
    assert settings.assistant_daily_limit == 20
    assert settings.assistant_question_max_chars == 500
    assert settings.assistant_keep_conversations is False
    assert settings.application_service_base_url == "http://localhost:8004"


def test_keeping_conversations_is_refused_until_it_is_built() -> None:
    with pytest.raises(ValidationError, match="task group 6"):
        Settings.model_validate(
            {"database_url": ASSISTANT_DB, "assistant_keep_conversations": True}
        )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("assistant_daily_limit", 0),
        ("assistant_daily_limit", 501),
        ("assistant_question_max_chars", 19),
        ("assistant_question_max_chars", 2001),
        ("assistant_model_timeout_seconds", 0.5),
        ("assistant_model_timeout_seconds", 61),
        ("assistant_retention_days", 0),
        ("assistant_retention_days", 366),
    ],
)
def test_assistant_bounds_are_enforced(field: str, value: float) -> None:
    with pytest.raises(ValidationError):
        Settings.model_validate({"database_url": ASSISTANT_DB, field: value})


def test_small_group_threshold_defaults_to_five(bare_env: pytest.MonkeyPatch) -> None:
    """skill-gap-insights 4.4: counts below five Candidates are hidden by default."""
    assert Settings().insights_small_group_threshold == 5


# --- job-alerts (task 2.1) -------------------------------------------------------

JOB_ALERT_DB = {"database_url": "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy"}


def test_job_alert_defaults(bare_env: pytest.MonkeyPatch) -> None:
    settings = Settings()
    assert settings.job_alerts_enabled is False
    assert settings.job_alert_run_clock == time(9, 0)
    assert settings.business_timezone == ZoneInfo("Asia/Jerusalem")
    assert settings.job_alert_max_jobs == 10
    assert settings.job_alert_send_concurrency == 10
    assert settings.job_alert_link_secret is None
    assert settings.job_alert_link_ttl_days == 90
    assert settings.email_link_base_url == "http://localhost:5173"
    assert settings.application_service_internal_api_key is None
    assert settings.identity_internal_api_key is None


def test_job_alert_keys_are_read_from_the_environment(bare_env: pytest.MonkeyPatch) -> None:
    for key, value in {
        "JOB_ALERTS_ENABLED": "true",
        "JOB_ALERT_RUN_TIME": "07:30",
        "BUSINESS_DAY_TIMEZONE": "Europe/London",
        "JOB_ALERT_MAX_JOBS": "5",
        "JOB_ALERT_SEND_CONCURRENCY": "3",
        "JOB_ALERT_LINK_SECRET": "per-env-secret",
        "JOB_ALERT_LINK_TTL_DAYS": "30",
        "EMAIL_LINK_BASE_URL": "https://app.test",
        "APPLICATION_SERVICE_INTERNAL_API_KEY": "app-key",
        "IDENTITY_INTERNAL_API_KEY": "id-key",
    }.items():
        bare_env.setenv(key, value)
    settings = Settings()
    assert settings.job_alerts_enabled is True
    assert settings.job_alert_run_clock == time(7, 30)
    assert settings.business_timezone == ZoneInfo("Europe/London")
    assert (settings.job_alert_max_jobs, settings.job_alert_send_concurrency) == (5, 3)
    assert settings.job_alert_link_secret == "per-env-secret"
    assert settings.job_alert_link_ttl_days == 30
    assert settings.email_link_base_url == "https://app.test"
    assert settings.application_service_internal_api_key == "app-key"
    assert settings.identity_internal_api_key == "id-key"


@pytest.mark.parametrize(
    "value", ["9:00", "24:00", "09:60", "0900", "09:00:00", " 09:00", "", "nine"]
)
def test_a_bad_run_time_stops_startup(bare_env: pytest.MonkeyPatch, value: str) -> None:
    with pytest.raises(ValidationError, match="JOB_ALERT_RUN_TIME"):
        Settings.model_validate({**JOB_ALERT_DB, "job_alert_run_time": value})


@pytest.mark.parametrize("value", ["00:00", "23:59", "09:00"])
def test_a_valid_run_time_loads(bare_env: pytest.MonkeyPatch, value: str) -> None:
    settings = Settings.model_validate({**JOB_ALERT_DB, "job_alert_run_time": value})
    assert settings.job_alert_run_clock.strftime("%H:%M") == value


@pytest.mark.parametrize("value", ["Mars/Olympus", "Asia/Jerusalim", "", "../etc/passwd"])
def test_an_unknown_timezone_stops_startup(bare_env: pytest.MonkeyPatch, value: str) -> None:
    with pytest.raises(ValidationError, match="BUSINESS_DAY_TIMEZONE"):
        Settings.model_validate({**JOB_ALERT_DB, "business_day_timezone": value})


@pytest.mark.parametrize("secret", [None, "", "   "])
def test_enabled_without_a_link_secret_stops_startup(
    bare_env: pytest.MonkeyPatch, secret: str | None
) -> None:
    with pytest.raises(ValidationError, match="JOB_ALERT_LINK_SECRET"):
        Settings.model_validate(
            {**JOB_ALERT_DB, "job_alerts_enabled": True, "job_alert_link_secret": secret}
        )


def test_disabled_needs_no_link_secret_and_enabled_with_one_loads(
    bare_env: pytest.MonkeyPatch,
) -> None:
    assert Settings.model_validate(JOB_ALERT_DB).job_alerts_enabled is False
    enabled = Settings.model_validate(
        {**JOB_ALERT_DB, "job_alerts_enabled": True, "job_alert_link_secret": "s3cret"}
    )
    assert enabled.job_alerts_enabled is True


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("job_alert_max_jobs", 0),
        ("job_alert_max_jobs", 51),
        ("job_alert_send_concurrency", 0),
        ("job_alert_send_concurrency", 101),
        ("job_alert_link_ttl_days", 0),
        ("job_alert_link_ttl_days", 366),
    ],
)
def test_job_alert_bounds_are_enforced(
    bare_env: pytest.MonkeyPatch, field: str, value: int
) -> None:
    with pytest.raises(ValidationError):
        Settings.model_validate({**JOB_ALERT_DB, field: value})


def test_env_example_documents_the_job_alert_defaults() -> None:
    example = Path(__file__).resolve().parents[2] / ".env.example"
    documented = dict(
        line.split("=", 1)
        for line in example.read_text().splitlines()
        if line and not line.startswith("#") and "=" in line
    )
    # The local demo runs with alerts on (job-alerts 5.2); the code default is off,
    # see test_job_alert_defaults.
    assert documented["JOB_ALERTS_ENABLED"] == "true"
    assert documented["JOB_ALERT_RUN_TIME"] == "09:00"
    assert documented["BUSINESS_DAY_TIMEZONE"] == "Asia/Jerusalem"
    assert documented["JOB_ALERT_MAX_JOBS"] == "10"
    assert documented["JOB_ALERT_LINK_TTL_DAYS"] == "90"
