from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import ApplicationServiceConfigError, Settings, check_settings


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


def test_settings_defaults_identify_application_service(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy")
    monkeypatch.delenv("SERVICE_NAME", raising=False)

    assert Settings().service_name == "application-service"


DB = "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy"


def _settings(**overrides: object) -> Settings:
    return Settings.model_validate({"database_url": DB, **overrides})


def test_defaults_pass_in_dev() -> None:
    settings = _settings()
    check_settings(settings)
    assert settings.thresholds.email_after.days == 7
    assert settings.thresholds.attention_after.days == 14
    assert settings.thresholds.stale_after.days == 30
    assert settings.sweep_trigger == "local"
    assert settings.queue_kind == "local"
    assert settings.notifier == "logging"


@pytest.mark.parametrize(
    "key",
    [
        "identity_internal_api_key",
        "job_internal_api_key",
        "candidate_internal_key",
        "application_internal_api_key",
    ],
)
def test_default_keys_refused_outside_dev(key: str) -> None:
    replaced = {
        name: "a-real-secret"
        for name in (
            "identity_internal_api_key",
            "job_internal_api_key",
            "candidate_internal_key",
            "application_internal_api_key",
        )
        if name != key
    }
    with pytest.raises(ApplicationServiceConfigError, match=key.upper()):
        check_settings(_settings(app_env="prod", **replaced))


def test_non_default_keys_accepted_outside_dev() -> None:
    check_settings(
        _settings(
            app_env="prod",
            identity_internal_api_key="a",
            job_internal_api_key="b",
            candidate_internal_key="c",
            application_internal_api_key="d",
        )
    )


@pytest.mark.parametrize(
    ("field", "name"),
    [("sweep_trigger", "SWEEP_TRIGGER"), ("queue_kind", "QUEUE_KIND"), ("notifier", "NOTIFIER")],
)
def test_unknown_selectors_fail(field: str, name: str) -> None:
    with pytest.raises(ApplicationServiceConfigError, match=name):
        check_settings(_settings(**{field: "bogus"}))


@pytest.mark.parametrize(
    "field",
    [
        "identity_client_timeout_seconds",
        "job_client_timeout_seconds",
        "candidate_client_timeout_seconds",
    ],
)
@pytest.mark.parametrize("value", [0, -1, 10.5, 60])
def test_peer_timeouts_bounded(field: str, value: float) -> None:
    with pytest.raises(ValidationError):
        _settings(**{field: value})


@pytest.mark.parametrize(
    "days",
    [(7, 7, 30), (14, 7, 30), (7, 30, 14), (0, 14, 30), (-1, 14, 30), (7, 14, 14)],
)
def test_invalid_thresholds_fail_startup(days: tuple[int, int, int]) -> None:
    settings = _settings(
        nudge_email_after_days=days[0], nudge_attention_after_days=days[1], stale_after_days=days[2]
    )
    with pytest.raises(ApplicationServiceConfigError):
        check_settings(settings)


def test_env_example_documents_every_setting() -> None:
    documented = {
        line.split("=", 1)[0]
        for line in (Path(__file__).resolve().parents[2] / ".env.example").read_text().splitlines()
        if line and not line.startswith("#")
    }
    assert {name.upper() for name in Settings.model_fields} == documented
