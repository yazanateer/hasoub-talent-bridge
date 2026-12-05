"""Scheduled expiry sweep (infra-baseline 2.10; requirement 4.6).

With EXPIRY_SWEEP_TRIGGER=scheduled the process runs no loop, and
``python -m app.cli expiry-sweep-run`` calls ``ExpiryService.run_once`` once inside an
advisory lock, so a run that overlaps another does nothing.
"""

import asyncio
import os
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app import cli
from app.core.config import KNOWN_EXPIRY_SWEEP_TRIGGERS, Settings
from app.models.enums import JobReason, JobStatus
from app.models.job import Job
from app.models.job_status_history import JobStatusHistory
from app.services.expiry_trigger import ScheduledExpiryTrigger, build_expiry_trigger
from app.services.run_lock import EXPIRY_SWEEP_LOCK_KEY, run_locked
from tests.conftest import requires_db
from tests.factories import make_job

KEY = EXPIRY_SWEEP_LOCK_KEY

# --- the trigger --------------------------------------------------------------------


def test_scheduled_is_a_known_trigger() -> None:
    settings = Settings(
        database_url="postgresql+asyncpg://unused/x",
        _env_file=None,
        expiry_sweep_trigger="Scheduled",
    )

    assert "scheduled" in KNOWN_EXPIRY_SWEEP_TRIGGERS
    assert isinstance(build_expiry_trigger(settings), ScheduledExpiryTrigger)


async def test_the_scheduled_trigger_runs_no_loop() -> None:
    ticks: list[int] = []

    async def tick() -> int:
        ticks.append(1)
        return 0

    trigger = ScheduledExpiryTrigger()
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

        assert await run_locked(async_sessionmaker(engine), KEY, work) == 2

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


def _fake_app(run_once: Callable[[], Awaitable[int]]) -> SimpleNamespace:
    return SimpleNamespace(
        state=SimpleNamespace(
            expiry_service=SimpleNamespace(run_once=run_once),
            identity_client=_Client(),
            candidate_client=_Client(),
            referral_count_source=object(),
            job_application_count_source=object(),
            normalization_client=_Client(),
        )
    )


@pytest.mark.integration
@requires_db
def test_the_command_sweeps_once(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    work, calls = _counting(result=2)
    app = _fake_app(work)
    monkeypatch.setattr("app.main.create_app", lambda: app)

    assert cli.main(["expiry-sweep-run"]) == 0

    assert calls == [1]
    assert capsys.readouterr().out.strip() == "expiry-sweep-run: closed=2"
    assert app.state.identity_client.closed and app.state.candidate_client.closed


@pytest.mark.integration
@requires_db
async def test_the_command_does_nothing_while_another_run_holds_the_lock(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    work, calls = _counting()
    app = _fake_app(work)
    monkeypatch.setattr("app.main.create_app", lambda: app)

    async with _engine() as engine, _held_elsewhere(engine):
        code = await asyncio.to_thread(cli.main, ["expiry-sweep-run"])

    assert code == 3
    assert calls == []
    assert "another run holds the lock" in capsys.readouterr().err
    assert app.state.identity_client.closed and app.state.candidate_client.closed


@asynccontextmanager
async def _expired_job() -> AsyncIterator[tuple[Any, uuid.UUID]]:
    """An Open job whose expiry date has passed, committed so the command sees it."""
    async with _engine() as engine:
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        async with sessions() as db:
            job = await make_job(db, posted_by=uuid.uuid4())
            job.expiry_date = date(2026, 1, 1)
            await db.commit()
        try:
            yield sessions, job.id
        finally:
            async with sessions() as db:
                await _remove(db, job.id)


async def _remove(db: AsyncSession, job_id: uuid.UUID) -> None:
    # job_status_history is append-only by trigger; the test lifts it inside its own
    # transaction to leave no rows behind, as demo-purge does.
    await db.execute(text('ALTER TABLE "job_status_history" DISABLE TRIGGER USER'))
    await db.execute(delete(JobStatusHistory).where(JobStatusHistory.job_id == job_id))
    await db.execute(text('ALTER TABLE "job_status_history" ENABLE TRIGGER USER'))
    await db.execute(delete(Job).where(Job.id == job_id))
    await db.commit()


@pytest.mark.integration
@requires_db
async def test_the_command_closes_an_expired_job_once_with_the_services_own_wiring(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from app.core.config import get_settings

    get_settings.cache_clear()
    async with _expired_job() as (sessions, job_id):
        try:
            assert await asyncio.to_thread(cli.main, ["expiry-sweep-run"]) == 0
            first = capsys.readouterr().out
            assert await asyncio.to_thread(cli.main, ["expiry-sweep-run"]) == 0
            second = capsys.readouterr().out
        finally:
            get_settings.cache_clear()

        async with sessions() as db:
            job = await db.get(Job, job_id)
            history = (
                await db.scalars(select(JobStatusHistory).where(JobStatusHistory.job_id == job_id))
            ).all()

    assert job is not None
    assert (job.status, job.closed_reason, job.revision) == (
        JobStatus.CLOSED,
        JobReason.EXPIRED,
        2,
    )
    assert len(history) == 1  # closed once; the second run found nothing to do
    assert first.startswith("expiry-sweep-run: closed=") and first.strip() != (
        "expiry-sweep-run: closed=0"
    )
    assert second.strip() == "expiry-sweep-run: closed=0"
