"""Scheduled reminders (infra-baseline 2.9; requirement 4.6).

With REMINDER_TRIGGER=scheduled the process runs no loop, and
``python -m app.cli reminders-run`` calls ``dispatch_due`` once inside an advisory
lock, so a run that overlaps another does nothing.
"""

import asyncio
import os
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import cli
from app.core.config import KNOWN_REMINDER_TRIGGERS
from app.services.reminder_trigger import ScheduledTrigger, build_reminder_trigger
from app.services.run_lock import REMINDERS_LOCK_KEY, run_locked
from tests.conftest import requires_db
from tests.factories import settings

# --- the trigger --------------------------------------------------------------------


def test_scheduled_is_a_known_trigger() -> None:
    assert "scheduled" in KNOWN_REMINDER_TRIGGERS
    assert isinstance(
        build_reminder_trigger(settings(reminder_trigger="Scheduled")), ScheduledTrigger
    )


async def test_the_scheduled_trigger_runs_no_loop() -> None:
    ticks: list[int] = []

    async def tick() -> int:
        ticks.append(1)
        return 0

    trigger = ScheduledTrigger()
    before = asyncio.all_tasks()

    await trigger.start(tick)
    await asyncio.sleep(0.05)

    assert ticks == []
    assert asyncio.all_tasks() == before  # no background task was started
    await trigger.stop()


# --- the run lock ---------------------------------------------------------------------


@asynccontextmanager
async def _engine() -> AsyncIterator[Any]:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        yield engine
    finally:
        await engine.dispose()


@asynccontextmanager
async def _held_elsewhere(engine: Any, key: int = REMINDERS_LOCK_KEY) -> AsyncIterator[None]:
    """Another run, on its own connection, holding the lock."""
    async with engine.connect() as other:
        await other.execute(text("select pg_advisory_lock(:key)"), {"key": key})
        try:
            yield
        finally:
            await other.execute(text("select pg_advisory_unlock(:key)"), {"key": key})


async def _lock_is_free(key: int = REMINDERS_LOCK_KEY) -> bool:
    """Asked from an engine of its own: a pooled connection that still held the lock
    would take it again (session locks are re-entrant) and hide a missing release."""
    async with _engine() as probe_engine, probe_engine.connect() as connection:
        taken: bool = (
            await connection.execute(text("select pg_try_advisory_lock(:key)"), {"key": key})
        ).scalar_one()
        if taken:
            await connection.execute(text("select pg_advisory_unlock(:key)"), {"key": key})
        return bool(taken)


def _counting(result: int = 2) -> tuple[Callable[[], Awaitable[int]], list[int]]:
    calls: list[int] = []

    async def work() -> int:
        calls.append(1)
        return result

    return work, calls


@pytest.mark.integration
@requires_db
async def test_a_run_does_the_work_once_and_releases_the_lock() -> None:
    async with _engine() as engine:
        work, calls = _counting()

        assert await run_locked(async_sessionmaker(engine), REMINDERS_LOCK_KEY, work) == 2

        assert calls == [1]
        assert await _lock_is_free()


@pytest.mark.integration
@requires_db
async def test_a_run_while_the_lock_is_held_does_nothing() -> None:
    async with _engine() as engine, _held_elsewhere(engine):
        work, calls = _counting()

        assert await run_locked(async_sessionmaker(engine), REMINDERS_LOCK_KEY, work) is None

        assert calls == []


@pytest.mark.integration
@requires_db
async def test_overlapping_runs_do_the_work_once() -> None:
    async with _engine() as engine:
        started = asyncio.Event()
        finish = asyncio.Event()
        calls: list[int] = []

        async def slow() -> int:
            calls.append(1)
            started.set()
            await finish.wait()
            return 1

        sessions = async_sessionmaker(engine)
        first = asyncio.create_task(run_locked(sessions, REMINDERS_LOCK_KEY, slow))
        await started.wait()
        second = await run_locked(sessions, REMINDERS_LOCK_KEY, slow)
        finish.set()

        assert (await first, second) == (1, None)
        assert calls == [1]


@pytest.mark.integration
@requires_db
async def test_the_lock_is_released_when_the_work_fails() -> None:
    async with _engine() as engine:

        async def boom() -> int:
            raise RuntimeError("dispatch failed")

        with pytest.raises(RuntimeError):
            await run_locked(async_sessionmaker(engine), REMINDERS_LOCK_KEY, boom)

        assert await _lock_is_free()


# --- the command --------------------------------------------------------------------


class _Client:
    def __init__(self) -> None:
        self.closed = False

    async def aclose(self) -> None:
        self.closed = True


def _fake_app(dispatch: Callable[[], Awaitable[int]]) -> SimpleNamespace:
    return SimpleNamespace(
        state=SimpleNamespace(
            reminder_dispatcher=SimpleNamespace(dispatch_due=dispatch),
            identity_client=_Client(),
            ai_matching_client=_Client(),
            candidate_activity_source=object(),
        )
    )


@pytest.mark.integration
@requires_db
def test_the_command_sends_the_due_reminders_once(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    work, calls = _counting(result=2)
    app = _fake_app(work)
    monkeypatch.setattr("app.main.create_app", lambda: app)

    assert cli.main(["reminders-run"]) == 0

    assert calls == [1]
    assert capsys.readouterr().out.strip() == "reminders-run: sent=2"
    assert app.state.identity_client.closed and app.state.ai_matching_client.closed


@pytest.mark.integration
@requires_db
async def test_the_command_does_nothing_while_another_run_holds_the_lock(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    work, calls = _counting()
    app = _fake_app(work)
    monkeypatch.setattr("app.main.create_app", lambda: app)

    async with _engine() as engine, _held_elsewhere(engine):
        code = await asyncio.to_thread(cli.main, ["reminders-run"])

    assert code == 3
    assert calls == []
    assert "another run holds the lock" in capsys.readouterr().err
    assert app.state.identity_client.closed and app.state.ai_matching_client.closed


@pytest.mark.integration
@requires_db
def test_the_command_runs_with_the_services_own_wiring(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("REMINDER_TRIGGER", "scheduled")
    get_settings.cache_clear()
    try:
        assert cli.main(["reminders-run"]) == 0
    finally:
        get_settings.cache_clear()

    assert capsys.readouterr().out.startswith("reminders-run: sent=")
