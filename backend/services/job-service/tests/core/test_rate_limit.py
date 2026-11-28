"""The public routes' per-address limit (public-job-board 4.5)."""

from datetime import UTC, datetime, timedelta

from app.core.rate_limit import UNKNOWN_CLIENT, RateLimiter, client_address


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 11, 28, 12, 0, 10, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


def test_allows_up_to_the_limit_then_refuses_with_the_wait() -> None:
    clock = Clock()
    limiter = RateLimiter(3, clock)
    assert [limiter.hit("a") for _ in range(3)] == [None, None, None]
    assert limiter.hit("a") == 50  # 10 s into the minute
    assert limiter.hit("b") is None  # other addresses are counted apart


def test_a_new_minute_resets_and_prunes() -> None:
    clock = Clock()
    limiter = RateLimiter(1, clock)
    limiter.hit("a")
    limiter.hit("b")
    assert limiter.hit("a") is not None and limiter.tracked == 2
    clock.now += timedelta(minutes=1)
    assert limiter.hit("a") is None
    assert limiter.tracked == 1


def test_the_wait_is_never_zero() -> None:
    clock = Clock()
    clock.now = clock.now.replace(second=59, microsecond=999_000)
    limiter = RateLimiter(0 + 1, clock)
    limiter.hit("a")
    assert limiter.hit("a") == 1


def test_client_address_trusts_only_the_configured_hops() -> None:
    assert client_address("10.0.0.1", "1.1.1.1, 2.2.2.2", 0) == "10.0.0.1"
    assert client_address("10.0.0.1", "1.1.1.1, 2.2.2.2", 1) == "2.2.2.2"
    assert client_address("10.0.0.1", "1.1.1.1, 2.2.2.2", 2) == "1.1.1.1"
    # A forged header longer than the trusted chain cannot pick an earlier address.
    assert client_address("10.0.0.1", "9.9.9.9, 1.1.1.1, 2.2.2.2", 1) == "2.2.2.2"
    assert client_address("10.0.0.1", "2.2.2.2", 2) == "10.0.0.1"
    assert client_address(None, None, 0) == UNKNOWN_CLIENT
