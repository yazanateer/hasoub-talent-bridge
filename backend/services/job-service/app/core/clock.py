from collections.abc import Callable
from datetime import UTC, date, datetime

Clock = Callable[[], datetime]


def utcnow() -> datetime:
    return datetime.now(UTC)


def utc_today(clock: Clock) -> date:
    """The current UTC calendar date; expiry is decided on this (referrers-and-jobs 9.1)."""
    return clock().astimezone(UTC).date()
