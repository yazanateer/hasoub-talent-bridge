"""Thread settings refuse startup naming the setting, never its value.

threads Requirements 15.7, 16.11, 19.11.
"""

from datetime import timedelta
from pathlib import Path

import pytest

from app.core.config import ThreadSettingsError, check_thread_settings
from tests.factories import settings


def test_defaults_give_a_30_minute_window() -> None:
    configured = settings(frontend_base_url="http://localhost:5173/")
    check_thread_settings(configured)
    assert configured.thread_window == timedelta(minutes=30)
    assert configured.thread_link_base_url == "http://localhost:5173"


@pytest.mark.parametrize("raw", ["1", "30", "1440", " 45 "])
def test_whole_minutes_in_range_are_accepted(raw: str) -> None:
    configured = settings(thread_notification_window_minutes=raw)
    check_thread_settings(configured)
    assert configured.thread_window == timedelta(minutes=int(raw))


@pytest.mark.parametrize("raw", ["0", "-5", "1.5", "1441", "", "thirty", "٣٠"])
def test_invalid_window_refuses_startup_naming_only_the_setting(raw: str) -> None:
    with pytest.raises(ThreadSettingsError) as caught:
        check_thread_settings(settings(thread_notification_window_minutes=raw))
    message = str(caught.value)
    assert "THREAD_NOTIFICATION_WINDOW_MINUTES" in message
    if raw.strip():
        assert raw.strip() not in message.replace("1440", "").replace(" 1 ", "")


@pytest.mark.parametrize(
    "raw", [None, "", "localhost:5173", "/relative", "ftp://x.example", " http://x.example"]
)
def test_missing_or_relative_frontend_base_url_refuses_startup(raw: str | None) -> None:
    with pytest.raises(ThreadSettingsError) as caught:
        check_thread_settings(settings(frontend_base_url=raw))
    assert "FRONTEND_BASE_URL" in str(caught.value)
    if raw:
        assert raw.strip() not in str(caught.value)


def test_identity_address_must_be_absolute() -> None:
    with pytest.raises(ThreadSettingsError) as caught:
        check_thread_settings(settings(identity_service_base_url="identity:8001"))
    assert "IDENTITY_SERVICE_BASE_URL" in str(caught.value)
    assert "identity:8001" not in str(caught.value)


def test_every_thread_setting_is_documented() -> None:
    text = (Path(__file__).resolve().parents[2] / ".env.example").read_text()
    for key in (
        "THREAD_NOTIFICATION_WINDOW_MINUTES=",
        "FRONTEND_BASE_URL=",
        "IDENTITY_SERVICE_BASE_URL=",
        "IDENTITY_INTERNAL_API_KEY=",
        "IDENTITY_CLIENT_TIMEOUT_SECONDS=",
    ):
        assert key in text
