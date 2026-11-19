"""Thread settings refuse startup naming the setting, never its value.

threads Requirements 15.7, 16.11, 19.10, 19.11.
"""

from datetime import timedelta
from pathlib import Path

import pytest

from app.core.config import JobServiceConfigError, Settings, check_settings

DB = "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy"


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "database_url": DB,
        "frontend_base_url": "http://localhost:5173",
        **overrides,
    }
    return Settings(_env_file=None, **values)  # type: ignore[arg-type]


def test_defaults() -> None:
    settings = _settings(frontend_base_url="http://localhost:5173/")
    check_settings(settings)
    assert settings.thread_window == timedelta(minutes=30)
    assert settings.thread_link_base_url == "http://localhost:5173"


@pytest.mark.parametrize("raw", ["0", "-1", "2.5", "1441", "", "abc"])
def test_invalid_window_refuses_startup(raw: str) -> None:
    with pytest.raises(JobServiceConfigError) as caught:
        check_settings(_settings(thread_notification_window_minutes=raw))
    assert "THREAD_NOTIFICATION_WINDOW_MINUTES" in str(caught.value)
    assert f"'{raw}'" not in str(caught.value)


@pytest.mark.parametrize("raw", [None, "", "localhost:5173", "/x", "mailto:a@b.c"])
def test_invalid_frontend_base_url_refuses_startup(raw: str | None) -> None:
    with pytest.raises(JobServiceConfigError) as caught:
        check_settings(_settings(frontend_base_url=raw))
    assert "FRONTEND_BASE_URL" in str(caught.value)
    if raw:
        assert raw not in str(caught.value)


def test_relative_identity_address_refuses_startup() -> None:
    with pytest.raises(JobServiceConfigError) as caught:
        check_settings(_settings(identity_service_base_url="identity:8001"))
    assert "IDENTITY_SERVICE_BASE_URL" in str(caught.value)


def test_thread_settings_are_documented() -> None:
    text = (Path(__file__).resolve().parents[2] / ".env.example").read_text()
    assert "THREAD_NOTIFICATION_WINDOW_MINUTES=" in text
    assert "FRONTEND_BASE_URL=" in text
