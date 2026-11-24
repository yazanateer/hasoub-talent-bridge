from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import (
    DEV_APPLICATION_INTERNAL_API_KEY,
    KNOWN_REFERRAL_COUNT_SOURCE_KINDS,
    JobServiceConfigError,
    Settings,
    check_settings,
)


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


def test_settings_defaults_identify_job_service(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy")
    monkeypatch.delenv("SERVICE_NAME", raising=False)

    assert Settings().service_name == "job-service"


# --- applications-external-flow: the `http` Referral_Count_Source ------------------

_DB = "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy"
_REAL_KEYS = {"identity_internal_api_key": "a", "job_internal_api_key": "b"}


def _settings(**overrides: object) -> Settings:
    return Settings.model_validate({"database_url": _DB, **overrides})


def test_referral_count_source_defaults() -> None:
    settings = _settings()
    assert settings.referral_count_source_kind == "unavailable"
    assert settings.application_service_base_url == "http://localhost:8004"
    assert settings.application_internal_api_key == DEV_APPLICATION_INTERNAL_API_KEY
    check_settings(settings)


def test_http_kind_is_known_and_an_unknown_kind_still_fails() -> None:
    assert KNOWN_REFERRAL_COUNT_SOURCE_KINDS == ("unavailable", "http")
    check_settings(_settings(referral_count_source_kind="http"))
    check_settings(_settings(referral_count_source_kind=" HTTP "))
    with pytest.raises(JobServiceConfigError, match="REFERRAL_COUNT_SOURCE_KIND"):
        check_settings(_settings(referral_count_source_kind="grpc"))


def test_default_application_key_refused_outside_dev_only_when_the_kind_is_http() -> None:
    # Not used while the kind is `unavailable`, so the placeholder is harmless there.
    check_settings(_settings(app_env="prod", **_REAL_KEYS))
    with pytest.raises(JobServiceConfigError, match="APPLICATION_INTERNAL_API_KEY"):
        check_settings(_settings(app_env="prod", referral_count_source_kind="http", **_REAL_KEYS))
    check_settings(
        _settings(
            app_env="prod",
            referral_count_source_kind="http",
            application_internal_api_key="a-real-secret",
            **_REAL_KEYS,
        )
    )


def test_env_example_documents_the_new_keys() -> None:
    text = (Path(__file__).resolve().parents[2] / ".env.example").read_text()
    assert "APPLICATION_SERVICE_BASE_URL=http://localhost:8004" in text
    assert "APPLICATION_INTERNAL_API_KEY=local-dev-application-internal-key" in text
    # The documented value connects the full local demo over HTTP
    # (ui-integration-and-demo-readiness 4.5, R12.2); `unavailable`, the code
    # default, is named as the standalone alternative.
    assert "REFERRAL_COUNT_SOURCE_KIND=http" in text
    assert "`unavailable` to run this service standalone" in text
