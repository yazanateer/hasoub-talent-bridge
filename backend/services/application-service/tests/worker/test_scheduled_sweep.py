"""Scheduled sweeps (infra-baseline 2.11; requirement 4.6).

With SWEEP_TRIGGER=scheduled the process runs no loop, and ``python -m app.cli
sweep-run`` calls ``SweepService.run_once`` once inside an advisory lock, so a run
that overlaps another does nothing. The sweep puts nudge emails and placements on
the queue for the Worker, so ``scheduled`` and the command both refuse a queue that
is consumed only inside the service.
"""

import asyncio
import os
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import boto3
import pytest
from moto import mock_aws
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import cli
from app.core.config import (
    KNOWN_SWEEP_TRIGGERS,
    ApplicationServiceConfigError,
    Settings,
    check_settings,
)
from app.services.run_lock import SWEEP_LOCK_KEY, run_locked
from app.services.sweep import SweepResult
from app.worker.trigger import ScheduledSweepTrigger, build_sweep_trigger
from tests.conftest import requires_db

KEY = SWEEP_LOCK_KEY
DB = "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy"
REGION = "eu-central-1"
RESULT = SweepResult(staled=1, flagged=2, emails_enqueued=3, placements_enqueued=4)


def _settings(**overrides: object) -> Settings:
    return Settings.model_validate({"database_url": DB, **overrides})


# --- the trigger and its settings ------------------------------------------------------


def test_scheduled_is_a_known_trigger() -> None:
    assert "scheduled" in KNOWN_SWEEP_TRIGGERS
    trigger = build_sweep_trigger(_settings(sweep_trigger="Scheduled", queue_kind="sqs"))
    assert isinstance(trigger, ScheduledSweepTrigger)


async def test_the_scheduled_trigger_runs_no_loop() -> None:
    ticks: list[int] = []

    async def tick() -> int:
        ticks.append(1)
        return 0

    trigger = ScheduledSweepTrigger()
    before = asyncio.all_tasks()

    await trigger.start(tick)
    await asyncio.sleep(0.05)

    assert ticks == []
    assert asyncio.all_tasks() == before  # no background task was started
    await trigger.stop()


def test_scheduled_with_the_local_queue_fails_naming_both_settings() -> None:
    with pytest.raises(ApplicationServiceConfigError) as raised:
        check_settings(_settings(sweep_trigger="scheduled", queue_kind="Local"))

    assert "SWEEP_TRIGGER=scheduled" in str(raised.value)
    assert "QUEUE_KIND=sqs" in str(raised.value)


def test_scheduled_with_the_managed_queue_is_accepted() -> None:
    check_settings(_settings(sweep_trigger="scheduled", queue_kind="sqs"))


# --- the run lock ---------------------------------------------------------------------


@asynccontextmanager
async def _engine() -> AsyncIterator[Any]:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        yield engine
    finally:
        await engine.dispose()


@asynccontextmanager
async def _held_elsewhere(engine: Any) -> AsyncIterator[None]:
    """Another run, on its own connection, holding the lock."""
    async with engine.connect() as other:
        await other.execute(text("select pg_advisory_lock(:key)"), {"key": KEY})
        try:
            yield
        finally:
            await other.execute(text("select pg_advisory_unlock(:key)"), {"key": KEY})


async def _lock_is_free() -> bool:
    """Asked from an engine of its own: a pooled connection that still held the lock
    would take it again (session locks are re-entrant) and hide a missing release."""
    async with _engine() as probe_engine, probe_engine.connect() as connection:
        taken: bool = (
            await connection.execute(text("select pg_try_advisory_lock(:key)"), {"key": KEY})
        ).scalar_one()
        if taken:
            await connection.execute(text("select pg_advisory_unlock(:key)"), {"key": KEY})
        return bool(taken)


def _counting(
    result: SweepResult = RESULT,
) -> tuple[Callable[[], Awaitable[SweepResult]], list[int]]:
    calls: list[int] = []

    async def work() -> SweepResult:
        calls.append(1)
        return result

    return work, calls


@pytest.mark.integration
@requires_db
async def test_a_run_does_the_work_once_and_releases_the_lock() -> None:
    async with _engine() as engine:
        work, calls = _counting()

        assert await run_locked(async_sessionmaker(engine), KEY, work) == RESULT

        assert calls == [1]
        assert await _lock_is_free()


@pytest.mark.integration
@requires_db
async def test_a_run_while_the_lock_is_held_does_nothing() -> None:
    async with _engine() as engine, _held_elsewhere(engine):
        work, calls = _counting()

        assert await run_locked(async_sessionmaker(engine), KEY, work) is None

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
        first = asyncio.create_task(run_locked(sessions, KEY, slow))
        await started.wait()
        second = await run_locked(sessions, KEY, slow)
        finish.set()

        assert (await first, second) == (1, None)
        assert calls == [1]


@pytest.mark.integration
@requires_db
async def test_the_lock_is_released_when_the_work_fails() -> None:
    async with _engine() as engine:

        async def boom() -> int:
            raise RuntimeError("sweep failed")

        with pytest.raises(RuntimeError):
            await run_locked(async_sessionmaker(engine), KEY, boom)

        assert await _lock_is_free()


# --- the command --------------------------------------------------------------------


class _Client:
    def __init__(self) -> None:
        self.closed = False

    async def aclose(self) -> None:
        self.closed = True


def _fake_app(
    run_once: Callable[[], Awaitable[SweepResult]], *, in_process: bool = False
) -> SimpleNamespace:
    return SimpleNamespace(
        state=SimpleNamespace(
            sweep_service=SimpleNamespace(run_once=run_once),
            queue=SimpleNamespace(consumes_in_process=in_process),
            identity_client=_Client(),
            job_client=_Client(),
            candidate_client=_Client(),
        )
    )


def _all_closed(app: SimpleNamespace) -> bool:
    state = app.state
    return all(c.closed for c in (state.identity_client, state.job_client, state.candidate_client))


@pytest.mark.integration
@requires_db
def test_the_command_sweeps_once(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    work, calls = _counting()
    app = _fake_app(work)
    monkeypatch.setattr("app.main.create_app", lambda: app)

    assert cli.main(["sweep-run"]) == 0

    assert calls == [1]
    assert capsys.readouterr().out.strip() == (
        "sweep-run: staled=1 flagged=2 nudge_emails=3 placements=4"
    )
    assert _all_closed(app)


@pytest.mark.integration
@requires_db
async def test_the_command_does_nothing_while_another_run_holds_the_lock(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    work, calls = _counting()
    app = _fake_app(work)
    monkeypatch.setattr("app.main.create_app", lambda: app)

    async with _engine() as engine, _held_elsewhere(engine):
        code = await asyncio.to_thread(cli.main, ["sweep-run"])

    assert code == 3
    assert calls == []
    assert "another run holds the lock" in capsys.readouterr().err
    assert _all_closed(app)


def test_the_command_refuses_a_queue_consumed_inside_the_service(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    work, calls = _counting()
    app = _fake_app(work, in_process=True)
    monkeypatch.setattr("app.main.create_app", lambda: app)

    assert cli.main(["sweep-run"]) == 2

    assert calls == []  # nothing swept, so nothing was queued to be lost
    assert "QUEUE_KIND=local" in capsys.readouterr().err
    assert _all_closed(app)


@pytest.fixture
def sqs_queue_url(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    for key, value in {
        "AWS_ACCESS_KEY_ID": "testing",
        "AWS_SECRET_ACCESS_KEY": "testing",
        "AWS_SESSION_TOKEN": "testing",
        "AWS_DEFAULT_REGION": REGION,
    }.items():
        monkeypatch.setenv(key, value)
    with mock_aws():
        client = boto3.client("sqs", region_name=REGION)
        yield client.create_queue(QueueName="hasoub-test-application")["QueueUrl"]


@pytest.mark.integration
@requires_db
def test_the_command_runs_with_the_services_own_wiring(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], sqs_queue_url: str
) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("SWEEP_TRIGGER", "scheduled")
    monkeypatch.setenv("QUEUE_KIND", "sqs")
    monkeypatch.setenv("QUEUE_URL", sqs_queue_url)
    monkeypatch.setenv("CLOUD_REGION", REGION)
    get_settings.cache_clear()
    try:
        assert cli.main(["sweep-run"]) == 0
    finally:
        get_settings.cache_clear()

    assert capsys.readouterr().out.startswith("sweep-run: staled=")
