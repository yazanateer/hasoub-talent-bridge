"""Pure rules of the candidate dashboard (admin-dashboard-and-analytics 2.2, 6.6, 6.9)."""

from datetime import UTC, date, datetime, timedelta

import pytest

from app.services.dashboard import (
    latest_before,
    median_days,
    resolve_period,
    whole_days,
)
from app.services.errors import InvalidPeriod

T0 = datetime(2026, 1, 1, tzinfo=UTC)


def _pair(days: float) -> tuple[datetime, datetime]:
    return T0, T0 + timedelta(days=days)


def test_median_needs_three_placements() -> None:
    assert median_days([]) is None
    assert median_days([_pair(10), _pair(20)]) is None


def test_median_odd_and_even() -> None:
    assert median_days([_pair(30), _pair(10), _pair(20)]) == 20.0
    assert median_days([_pair(10), _pair(20), _pair(30), _pair(41)]) == 25.0
    assert median_days([_pair(1.25), _pair(1.25), _pair(1.25)]) == 1.2  # one decimal


def test_latest_approval_before_placement_wins_when_approved_twice() -> None:
    placed = T0 + timedelta(days=100)
    first, second, after = T0, T0 + timedelta(days=60), T0 + timedelta(days=120)
    assert latest_before([first, second, after], placed) == second
    assert latest_before([after], placed) is None


def test_whole_days_round_down_and_never_negative() -> None:
    assert whole_days(T0, T0 + timedelta(days=13, hours=23, minutes=59)) == 13
    assert whole_days(T0, T0 + timedelta(days=14)) == 14
    assert whole_days(T0 + timedelta(days=1), T0) == 0


def test_default_period_is_the_last_twelve_months() -> None:
    period = resolve_period(None, None, date(2026, 11, 28))
    assert (period.start, period.end) == (date(2025, 12, 1), date(2026, 11, 28))
    early = resolve_period(None, date(2026, 3, 5), date(2026, 11, 28))
    assert early.start == date(2025, 4, 1)


@pytest.mark.parametrize(
    ("start", "end"),
    [
        (date(2026, 5, 2), date(2026, 5, 1)),  # end before start
        (date(2023, 1, 1), date(2026, 1, 1)),  # 37 months
    ],
)
def test_invalid_periods(start: date, end: date) -> None:
    with pytest.raises(InvalidPeriod):
        resolve_period(start, end, date(2026, 11, 28))


def test_a_36_month_period_is_allowed() -> None:
    period = resolve_period(date(2024, 1, 1), date(2026, 12, 31), date(2026, 11, 28))
    assert period.start == date(2024, 1, 1)
