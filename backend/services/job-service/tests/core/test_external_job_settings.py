"""External_Job_Feed settings (external-job-feed 2.1; Requirements 4.5, 4.11, 6.6, 26.2)."""

import pytest
from pydantic import ValidationError

from app.core.config import JobServiceConfigError, Settings, check_settings

_DB = "postgresql+asyncpg://svc:a-real-password@db.internal:5432/svc"
_REAL = {
    "database_url": _DB,
    "identity_internal_api_key": "real-identity",
    "job_internal_api_key": "real-job",
    "application_internal_api_key": "real-application",
    "job_normalization_internal_api_key": "real-normalization",
    "job_normalization_client_kind": "http",
    "frontend_base_url": "http://frontend.test",
}


def _settings(**values: object) -> Settings:
    # model_validate reads no environment variable and no .env file.
    return Settings.model_validate({**_REAL, **values})


def test_defaults() -> None:
    settings = _settings()
    assert settings.external_job_min_interval_hours == 20
    assert settings.external_job_missing_threshold == 2
    assert settings.external_job_suspicious_ratio == 0.5
    assert settings.external_job_fetch_timeout_seconds == 10
    assert settings.external_job_max_response_bytes == 5_000_000
    assert settings.external_job_max_requests_per_source == 20
    assert settings.external_job_max_jobs_per_source == 2_000
    assert settings.external_job_max_redirects == 3
    assert settings.external_job_open_ended_expiry_days == 30
    assert settings.external_job_content_retention_days == 180
    assert settings.external_job_duplicate_strong_threshold == 0.85
    assert settings.external_job_normalization_concurrency == 5
    assert settings.external_job_normalization_max_attempts == 3
    # The code default keeps the manual trigger off (6.6).
    assert settings.external_job_manual_trigger is False


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("external_job_fetch_timeout_seconds", 31),
        ("external_job_fetch_timeout_seconds", 0),
        ("external_job_missing_threshold", 0),
        ("external_job_max_redirects", 4),
        ("external_job_suspicious_ratio", 0),
    ],
)
def test_out_of_range_values_are_refused_without_echoing_them(field: str, value: object) -> None:
    with pytest.raises(ValidationError) as raised:
        _settings(**{field: value})
    assert field in str(raised.value)
    assert f"input_value={value}" not in str(raised.value)


def test_interval_below_one_hour_is_refused_outside_dev_naming_the_setting() -> None:
    with pytest.raises(JobServiceConfigError) as raised:
        check_settings(_settings(app_env="aws-dev", external_job_min_interval_hours=0.5))
    assert "EXTERNAL_JOB_MIN_INTERVAL_HOURS" in str(raised.value)
    assert "0.5" not in str(raised.value)


def test_interval_below_one_hour_is_allowed_in_dev() -> None:
    check_settings(_settings(app_env="dev", external_job_min_interval_hours=0))


def test_placeholder_normalization_key_is_refused_outside_dev() -> None:
    with pytest.raises(JobServiceConfigError) as raised:
        check_settings(
            _settings(
                app_env="aws-dev",
                job_normalization_internal_api_key="local-dev-job-normalization-key",
            )
        )
    assert "JOB_NORMALIZATION_INTERNAL_API_KEY" in str(raised.value)
    assert "local-dev-job-normalization-key" not in str(raised.value)


def test_placeholder_key_is_not_in_use_without_the_http_client() -> None:
    check_settings(
        _settings(
            app_env="aws-dev",
            job_normalization_client_kind="unavailable",
            job_normalization_internal_api_key="local-dev-job-normalization-key",
        )
    )


def test_unknown_normalization_client_kind_is_refused() -> None:
    with pytest.raises(JobServiceConfigError, match="JOB_NORMALIZATION_CLIENT_KIND"):
        check_settings(_settings(job_normalization_client_kind="carrier-pigeon"))


def test_possible_threshold_above_strong_is_refused() -> None:
    with pytest.raises(JobServiceConfigError, match="DUPLICATE_POSSIBLE_THRESHOLD"):
        check_settings(
            _settings(
                external_job_duplicate_strong_threshold=0.6,
                external_job_duplicate_possible_threshold=0.7,
            )
        )
