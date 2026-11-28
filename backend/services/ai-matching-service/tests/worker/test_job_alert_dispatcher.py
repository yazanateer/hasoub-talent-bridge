"""JobAlertDispatcher (job-alerts 3.5; requirements 2.4, 2.6)."""

import asyncio

import pytest

from app.worker.job_alert_dispatcher import JobAlertDispatcher


class Ticks:
    def __init__(self, *, fail_first: bool = False) -> None:
        self.count = 0
        self.fail_first = fail_first

    async def __call__(self) -> None:
        self.count += 1
        if self.fail_first and self.count == 1:
            raise RuntimeError("tick failed")


async def test_disabled_never_ticks() -> None:
    ticks = Ticks()
    dispatcher = JobAlertDispatcher(ticks, enabled=False, interval_seconds=0.01)
    await dispatcher.start()
    await asyncio.sleep(0.05)
    assert ticks.count == 0 and not dispatcher.running
    await dispatcher.stop()


async def test_ticks_at_start_then_every_interval_until_stopped() -> None:
    ticks = Ticks()
    dispatcher = JobAlertDispatcher(ticks, enabled=True, interval_seconds=0.01)
    await dispatcher.start()
    await asyncio.sleep(0)  # the first tick happens at once, before any interval
    await asyncio.sleep(0)
    assert ticks.count >= 1
    await asyncio.sleep(0.06)
    assert ticks.count >= 3 and dispatcher.running

    await dispatcher.stop()
    stopped_at = ticks.count
    await asyncio.sleep(0.03)
    assert ticks.count == stopped_at and not dispatcher.running


async def test_a_failed_tick_does_not_stop_the_dispatcher() -> None:
    ticks = Ticks(fail_first=True)
    dispatcher = JobAlertDispatcher(ticks, enabled=True, interval_seconds=0.01)
    await dispatcher.start()
    await asyncio.sleep(0.05)
    assert ticks.count >= 2 and dispatcher.running
    await dispatcher.stop()


async def test_starting_twice_runs_one_loop() -> None:
    ticks = Ticks()
    dispatcher = JobAlertDispatcher(ticks, enabled=True, interval_seconds=3600)
    await dispatcher.start()
    await dispatcher.start()
    await asyncio.sleep(0.01)
    assert ticks.count == 1
    await dispatcher.stop()


@pytest.mark.parametrize("interval", [0, -1, 3601])
def test_the_interval_is_bounded(interval: float) -> None:
    with pytest.raises(ValueError):
        JobAlertDispatcher(Ticks(), enabled=True, interval_seconds=interval)
