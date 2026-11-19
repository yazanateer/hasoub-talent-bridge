"""The in-process digest dispatcher loop (threads 15.10, 15.11)."""

import asyncio

import pytest

from app.core.config import get_settings
from app.main import create_app
from app.worker.digest_dispatcher import DigestDispatcher


async def test_ticks_at_start_then_on_the_interval_and_stops() -> None:
    ticks: list[int] = []

    async def tick() -> int:
        ticks.append(1)
        return 0

    dispatcher = DigestDispatcher(tick, interval_seconds=0.01)
    await dispatcher.start()
    await asyncio.sleep(0)
    assert len(ticks) == 1  # overdue windows are handled right after startup
    await asyncio.sleep(0.05)
    assert len(ticks) >= 3
    await dispatcher.stop()
    assert not dispatcher.running
    count = len(ticks)
    await asyncio.sleep(0.03)
    assert len(ticks) == count


async def test_a_failing_tick_does_not_stop_the_loop() -> None:
    calls: list[int] = []

    async def tick() -> None:
        calls.append(1)
        raise RuntimeError("boom")

    dispatcher = DigestDispatcher(tick, interval_seconds=0.01)
    await dispatcher.start()
    await asyncio.sleep(0.04)
    await dispatcher.stop()
    assert len(calls) >= 2


@pytest.mark.parametrize("interval", [0, -1, 61])
def test_interval_must_keep_the_60_second_bound(interval: float) -> None:
    async def tick() -> None:
        return None

    with pytest.raises(ValueError):
        DigestDispatcher(tick, interval_seconds=interval)


def test_the_app_runs_one_dispatcher_on_the_notification_policy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy")
    get_settings.cache_clear()
    app = create_app()
    get_settings.cache_clear()
    assert isinstance(app.state.digest_dispatcher, DigestDispatcher)
    assert app.state.thread_after_commit == app.state.thread_notifications.on_message
