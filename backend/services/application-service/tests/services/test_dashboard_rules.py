"""The stalled-application rule (admin-dashboard-and-analytics 2.1, 2.5, 2.7)."""

from datetime import UTC, datetime, timedelta

import pytest

from app.models.enums import ApplicationStatus
from app.services.dashboard_rules import STALLED_STATUSES, stalled_days, whole_days

NOW = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)
THRESHOLD = 14


@pytest.mark.parametrize("status", list(ApplicationStatus))
def test_only_submitted_interviewing_and_offer_can_stall(status: ApplicationStatus) -> None:
    long_ago = NOW - timedelta(days=60)
    result = stalled_days(status, long_ago, NOW, THRESHOLD)
    if status in {
        ApplicationStatus.SUBMITTED,
        ApplicationStatus.INTERVIEWING,
        ApplicationStatus.OFFER,
    }:
        assert result == 60
    else:
        assert result is None


def test_the_watched_statuses_exclude_stale_and_every_terminal_status() -> None:
    assert ApplicationStatus.STALE not in STALLED_STATUSES
    for terminal in (
        ApplicationStatus.HIRED,
        ApplicationStatus.REJECTED,
        ApplicationStatus.WITHDRAWN,
        ApplicationStatus.DECLINED_BY_CANDIDATE,
    ):
        assert terminal not in STALLED_STATUSES


def test_exactly_at_the_threshold_needs_attention() -> None:
    changed = NOW - timedelta(days=THRESHOLD)
    assert stalled_days(ApplicationStatus.SUBMITTED, changed, NOW, THRESHOLD) == THRESHOLD


def test_one_second_before_the_threshold_does_not() -> None:
    changed = NOW - timedelta(days=THRESHOLD) + timedelta(seconds=1)
    assert stalled_days(ApplicationStatus.SUBMITTED, changed, NOW, THRESHOLD) is None


def test_days_are_rounded_down_and_never_negative() -> None:
    assert whole_days(NOW - timedelta(days=3, hours=23), NOW) == 3
    assert whole_days(NOW + timedelta(hours=5), NOW) == 0
