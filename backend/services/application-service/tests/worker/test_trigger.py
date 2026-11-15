"""Sweep triggers: tick at start, keep ticking after a failure, clean stop, disabled."""

import asyncio

import pytest

from app.core.config import ApplicationServiceConfigError, Settings
from app.worker.trigger import (
    DisabledSweepTrigger,
    LocalIntervalSweepTrigger,
    ManualSweepTrigger,
    build_sweep_trigger,
)

DB = "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy"


async def test_local_trigger_ticks_at_start_then_on_the_interval() -> None:
    ticks = 0
    three = asyncio.Event()

    async def tick() -> None:
        nonlocal ticks
        ticks += 1
        if ticks == 3:
            three.set()

    trigger = LocalIntervalSweepTrigger(0.01)
    await trigger.start(tick)
    await asyncio.wait_for(three.wait(), timeout=5)
    await trigger.stop()
    stopped_at = ticks
    await asyncio.sleep(0.05)
    assert ticks == stopped_at >= 3


async def test_local_trigger_survives_a_failing_tick() -> None:
    ticks = 0
    done = asyncio.Event()

    async def tick() -> None:
        nonlocal ticks
        ticks += 1
        if ticks == 1:
            raise RuntimeError("boom")
        done.set()

    trigger = LocalIntervalSweepTrigger(0.01)
    await trigger.start(tick)
    await asyncio.wait_for(done.wait(), timeout=5)
    await trigger.stop()
    await trigger.stop()
    assert ticks >= 2


async def test_disabled_trigger_never_ticks() -> None:
    async def tick() -> None:
        raise AssertionError("must not tick")

    trigger = DisabledSweepTrigger()
    await trigger.start(tick)
    await asyncio.sleep(0.02)
    await trigger.stop()


async def test_manual_trigger_runs_one_tick_per_call() -> None:
    ticks = 0

    async def tick() -> int:
        nonlocal ticks
        ticks += 1
        return ticks

    trigger = ManualSweepTrigger()
    with pytest.raises(RuntimeError):
        await trigger.tick()
    await trigger.start(tick)
    assert await trigger.tick() == 1
    assert await trigger.tick() == 2
    await trigger.stop()


def test_build_sweep_trigger() -> None:
    def settings(value: str) -> Settings:
        return Settings.model_validate({"database_url": DB, "sweep_trigger": value})

    assert isinstance(build_sweep_trigger(settings("local")), LocalIntervalSweepTrigger)
    assert isinstance(build_sweep_trigger(settings(" Disabled ")), DisabledSweepTrigger)
    with pytest.raises(ApplicationServiceConfigError, match="SWEEP_TRIGGER"):
        build_sweep_trigger(settings("eventbridge"))
