"""Threshold math, with no database or clock (8.1, 8.2, 8.12, 9.1)."""

from datetime import UTC, datetime, timedelta

import pytest

from app.services.nudges import DueActions, Thresholds, due_actions, validate_thresholds

START = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
DEFAULTS = validate_thresholds(7, 14, 30)


def test_defaults() -> None:
    assert Thresholds(timedelta(days=7), timedelta(days=14), timedelta(days=30)) == DEFAULTS


@pytest.mark.parametrize(
    ("elapsed", "expected"),
    [
        (timedelta(days=6, hours=23), DueActions(False, False, False)),
        (timedelta(days=7), DueActions(True, False, False)),
        (timedelta(days=13), DueActions(True, False, False)),
        (timedelta(days=14), DueActions(True, True, False)),
        (timedelta(days=29), DueActions(True, True, False)),
        (timedelta(days=30), DueActions(True, True, True)),
        (timedelta(days=31), DueActions(True, True, True)),
    ],
)
def test_due_actions(elapsed: timedelta, expected: DueActions) -> None:
    assert due_actions(START + elapsed, START, DEFAULTS) == expected


def test_custom_thresholds() -> None:
    t = validate_thresholds(1, 2, 3)
    assert due_actions(START + timedelta(days=2), START, t) == DueActions(True, True, False)


@pytest.mark.parametrize(
    "days",
    [(7, 7, 30), (7, 14, 14), (30, 14, 7), (14, 7, 30), (0, 14, 30), (-7, 14, 30), (7, -1, 30)],
)
def test_invalid_thresholds_rejected(days: tuple[int, int, int]) -> None:
    with pytest.raises(ValueError):
        validate_thresholds(*days)
