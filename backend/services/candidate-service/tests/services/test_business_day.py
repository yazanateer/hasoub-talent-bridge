"""The business day and month in Asia/Jerusalem (admin-dashboard-and-analytics 3.1, 6.3)."""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.core.config import Settings
from app.services.business_day import (
    day_window,
    local_date,
    month_of,
    months_between,
    today_window,
)

TZ = ZoneInfo("Asia/Jerusalem")


def test_an_ordinary_day_is_24_hours_starting_at_local_midnight() -> None:
    start, end = day_window(date(2026, 11, 28), TZ)
    assert start == datetime(2026, 11, 27, 22, 0, tzinfo=UTC)  # UTC+2 in winter
    assert end - start == timedelta(hours=24)


def test_the_spring_change_day_is_23_hours() -> None:
    # Israel moved to summer time on Friday 27 March 2026.
    start, end = day_window(date(2026, 3, 27), TZ)
    assert start == datetime(2026, 3, 26, 22, 0, tzinfo=UTC)
    assert end == datetime(2026, 3, 27, 21, 0, tzinfo=UTC)
    assert end - start == timedelta(hours=23)


def test_the_autumn_change_day_is_25_hours() -> None:
    # Israel went back to winter time on Sunday 25 October 2026.
    start, end = day_window(date(2026, 10, 25), TZ)
    assert start == datetime(2026, 10, 24, 21, 0, tzinfo=UTC)
    assert end == datetime(2026, 10, 25, 22, 0, tzinfo=UTC)
    assert end - start == timedelta(hours=25)


def test_a_2330_local_meeting_belongs_to_that_local_day() -> None:
    meeting = datetime(2026, 11, 28, 23, 30, tzinfo=TZ).astimezone(UTC)
    assert meeting.date() == date(2026, 11, 28)
    morning = datetime(2026, 11, 28, 8, 0, tzinfo=TZ)
    start, end = today_window(morning, TZ)
    assert start <= meeting < end
    # And 00:30 local the next day is outside it, though still 28 Nov in UTC.
    next_day = datetime(2026, 11, 29, 0, 30, tzinfo=TZ).astimezone(UTC)
    assert next_day.date() == date(2026, 11, 28)
    assert not start <= next_day < end
    assert local_date(next_day, TZ) == date(2026, 11, 29)


def test_month_of_uses_the_local_calendar() -> None:
    # 22:30 UTC on 31 October is already 1 November in Israel.
    assert month_of(datetime(2026, 10, 31, 22, 30, tzinfo=UTC), TZ) == "2026-11"
    assert month_of(datetime(2026, 10, 31, 21, 30, tzinfo=UTC), TZ) == "2026-10"


def test_months_between_spans_years() -> None:
    assert months_between(date(2025, 11, 15), date(2026, 2, 1)) == [
        "2025-11",
        "2025-12",
        "2026-01",
        "2026-02",
    ]
    assert months_between(date(2026, 5, 1), date(2026, 5, 31)) == ["2026-05"]


def test_an_unknown_timezone_fails_settings() -> None:
    with pytest.raises(ValueError, match="BUSINESS_DAY_TIMEZONE"):
        Settings(database_url="postgresql+asyncpg://x/y", business_day_timezone="Mars/Base")
    with pytest.raises(ValueError, match="CANDIDATE_ACTIVITY_SOURCE_KIND"):
        Settings(database_url="postgresql+asyncpg://x/y", candidate_activity_source_kind="ftp")
    ok = Settings(database_url="postgresql+asyncpg://x/y")
    assert ok.business_tz == TZ and ok.dashboard_candidate_inactive_days == 14
