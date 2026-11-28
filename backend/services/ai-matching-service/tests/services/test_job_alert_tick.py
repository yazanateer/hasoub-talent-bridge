"""The Alert_Run tick and the wired run (job-alerts 3.5; requirements 1.8, 2.4, 2.6, 5.3).

The tick tests use the rolled-back test session. The last test runs the wired
service on real connections with concurrency above 1, the way the dispatcher does
in production, and removes its own rows afterwards.
"""

import os
import uuid
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.clients.identity import Contact
from app.core.config import Settings
from app.models import BASELINE_DATE, JobAlertRun
from app.services.job_alert_run import RUN_LOCK_KEY, JobAlertRunService
from app.wiring import job_alert_run
from tests.conftest import requires_db
from tests.fakes import FakeAppliedJobs, FakeIdentity, RecordingSender, sessions_for
from tests.services.test_job_alert_run_discovery import candidate, pair
from tests.services.test_job_alert_settings import ACCOUNT, Clock, items

pytestmark = [pytest.mark.integration, requires_db]

TZ = ZoneInfo("Asia/Jerusalem")
NINE = time(9, 0)
# 28 November 2026 is winter time in Israel: 09:00 local is 07:00 UTC.
BEFORE_NINE = datetime(2026, 11, 28, 6, 59, tzinfo=UTC)
AT_NINE = datetime(2026, 11, 28, 7, 0, tzinfo=UTC)
LATE = datetime(2026, 11, 28, 21, 30, tzinfo=UTC)  # 23:30 local, same day
DAY = date(2026, 11, 28)


class Env:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.clock = Clock()
        self.sender = RecordingSender()
        identity = FakeIdentity()
        identity.contacts[ACCOUNT] = Contact(email="dana@example.org", locale="ar")
        self.service = JobAlertRunService(
            sessions_for(db),
            applied=FakeAppliedJobs(),
            contacts=identity,
            sender=self.sender,
            concurrency=1,
            clock=self.clock,
        )

    async def tick(self, at: datetime) -> object:
        self.clock.now = at
        return await self.service.tick(timezone=TZ, run_time=NINE)

    async def run_row(self, day: date) -> JobAlertRun | None:
        return await self.db.scalar(
            select(JobAlertRun)
            .where(JobAlertRun.business_date == day)
            .execution_options(populate_existing=True)
        )


@pytest.fixture
async def env(db_session: AsyncSession) -> Env:
    await candidate(db_session)
    await db_session.commit()
    return Env(db_session)


async def test_the_first_tick_runs_the_baseline_and_waits_for_nine(env: Env) -> None:
    await pair(env.db, "job-before-launch")
    await env.db.commit()

    assert await env.tick(BEFORE_NINE) is None

    assert await env.run_row(BASELINE_DATE) is not None
    assert await env.run_row(DAY) is None
    assert await items(env.db) == {"job-before-launch": "suppressed"}  # 1.8
    assert env.sender.sent == []


async def test_the_run_is_due_at_nine_local_and_only_once_a_day(env: Env) -> None:
    await env.tick(BEFORE_NINE)  # baseline, nothing open yet
    await pair(env.db, "job-1")
    await env.db.commit()

    outcome = await env.tick(AT_NINE)
    assert outcome is not None and env.sender.sent[0]["jobs"] == ["job-1"]
    row = await env.run_row(DAY)
    assert row is not None and row.finished_at is not None

    await pair(env.db, "job-2")
    await env.db.commit()
    assert await env.tick(LATE) is None  # finished: not due again today (5.3)
    assert len(env.sender.sent) == 1


async def test_a_late_first_tick_still_runs_the_day(env: Env) -> None:
    """The service was down at 09:00; it comes up at 23:30 the same day (2.6)."""
    await env.tick(BEFORE_NINE)
    await pair(env.db, "job-1")
    await env.db.commit()

    assert await env.tick(LATE) is not None
    assert [email["day"] for email in env.sender.sent] == [DAY]


async def test_a_tick_while_another_instance_holds_the_lock_does_nothing(env: Env) -> None:
    await pair(env.db, "job-1")
    await env.db.commit()
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.connect() as other:
            assert await other.scalar(select(text(f"pg_try_advisory_lock({RUN_LOCK_KEY})")))
            assert await env.tick(AT_NINE) is None
            # Not even the baseline ran: the other instance owns the tick.
            assert await env.run_row(BASELINE_DATE) is None
            await other.scalar(select(text(f"pg_advisory_unlock({RUN_LOCK_KEY})")))
            await other.commit()
    finally:
        await engine.dispose()

    assert await env.tick(AT_NINE) is not None


async def test_the_lock_is_released_after_each_tick(env: Env) -> None:
    await env.tick(AT_NINE)
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.connect() as other:
            taken = await other.scalar(select(text(f"pg_try_advisory_lock({RUN_LOCK_KEY})")))
            assert taken is True
            await other.scalar(select(text(f"pg_advisory_unlock({RUN_LOCK_KEY})")))
    finally:
        await engine.dispose()


# --- the wired service on real connections -----------------------------------------------


async def test_the_wired_run_sends_with_concurrency_on_real_connections() -> None:
    """job_alert_run as main builds it, with concurrency 5 over separate connections."""
    tag = uuid.uuid4().hex[:8]
    accounts = [f"acc-{tag}-{n}" for n in range(6)]
    day = date(2099, 1, 1)  # a day no other test uses; its run row is removed below
    engine = create_async_engine(os.environ["DATABASE_URL"])
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    settings = Settings.model_validate(
        {
            "database_url": os.environ["DATABASE_URL"],
            "job_alerts_enabled": True,
            "job_alert_link_secret": "test-secret",
            "job_alert_send_concurrency": 5,
            "application_service_internal_api_key": "k",
        }
    )
    identity = FakeIdentity()
    for account in accounts:
        identity.contacts[account] = Contact(email=f"{account}@example.org", locale="he")
    sender = RecordingSender()
    # main's settings and real sessions, with the in-memory peers in place of HTTP and SMTP.
    service = JobAlertRunService(
        sessions,
        applied=FakeAppliedJobs(),
        contacts=identity,
        sender=sender,
        max_jobs=settings.job_alert_max_jobs,
        concurrency=settings.job_alert_send_concurrency,
    )
    try:
        async with sessions() as db:
            for n, account in enumerate(accounts):
                await candidate(db, account, f"rec-{tag}-{n}")
                await pair(db, f"job-{tag}-{n}", record=f"rec-{tag}-{n}")
            await db.commit()

        outcome = await service.run(day)

        mine = sorted(r["account"] for r in sender.sent if r["account"] in accounts)
        assert mine == sorted(accounts)
        assert outcome.failed == 0
    finally:
        async with sessions() as db:
            await db.execute(
                text("DELETE FROM job_alert_item WHERE account_identifier LIKE :p"),
                {"p": f"acc-{tag}-%"},
            )
            await db.execute(
                text("DELETE FROM job_alert WHERE account_identifier LIKE :p"),
                {"p": f"acc-{tag}-%"},
            )
            await db.execute(text("DELETE FROM job_alert_run WHERE business_date = :d"), {"d": day})
            await db.execute(
                text("DELETE FROM match_result WHERE job_id LIKE :p"), {"p": f"job-{tag}-%"}
            )
            await db.execute(
                text("DELETE FROM job_snapshot WHERE job_id LIKE :p"), {"p": f"job-{tag}-%"}
            )
            await db.execute(
                text("DELETE FROM candidate_snapshot WHERE record_id LIKE :p"),
                {"p": f"rec-{tag}-%"},
            )
            await db.commit()
        await engine.dispose()


def test_the_wiring_builds_the_run_from_settings() -> None:
    settings = Settings.model_validate(
        {
            "database_url": "postgresql+asyncpg://x@localhost/z",
            "job_alerts_enabled": True,
            "job_alert_link_secret": "s",
            "job_alert_max_jobs": 7,
            "job_alert_send_concurrency": 3,
        }
    )
    service = job_alert_run(settings, async_sessionmaker(), FakeIdentity())
    assert (service._max_jobs, service._concurrency) == (7, 3)


# --- run_now: the operator command's path (job-alerts 5.1) -----------------------------


async def test_run_now_runs_the_day_whatever_the_time(env: Env) -> None:
    await env.tick(BEFORE_NINE)  # baseline, before nine: nothing due
    await pair(env.db, "job-1")
    await env.db.commit()
    env.clock.now = BEFORE_NINE

    outcome = await env.service.run_now(DAY)

    assert outcome is not None and outcome.sent == 1
    assert [email["jobs"] for email in env.sender.sent] == [["job-1"]]
    # Running the same day again sends nothing more (5.3).
    again = await env.service.run_now(DAY)
    assert again is not None and again.sent == 0 and len(env.sender.sent) == 1


async def test_run_now_with_baseline_treats_open_jobs_as_sent(env: Env) -> None:
    await pair(env.db, "job-before")
    await env.db.commit()

    outcome = await env.service.run_now(DAY, baseline=True)

    assert outcome is not None and outcome.sent == 0
    assert await items(env.db) == {"job-before": "suppressed"}


async def test_run_now_waits_for_nobody_and_skips_when_locked(env: Env) -> None:
    await pair(env.db, "job-1")
    await env.db.commit()
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.connect() as other:
            await other.scalar(select(text(f"pg_try_advisory_lock({RUN_LOCK_KEY})")))
            assert await env.service.run_now(DAY) is None
            await other.scalar(select(text(f"pg_advisory_unlock({RUN_LOCK_KEY})")))
            await other.commit()
    finally:
        await engine.dispose()
    assert env.sender.sent == []


# --- the command ----------------------------------------------------------------------


def test_the_command_refuses_while_alerts_are_off(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from app import cli

    class _Settings:
        job_alerts_enabled = False

    def _no_db() -> None:
        raise AssertionError("the database must not be opened")

    monkeypatch.setattr(cli, "get_settings", lambda: _Settings())
    monkeypatch.setattr(cli, "get_sessionmaker", _no_db)
    assert cli.main(["job-alerts-run", "--date", "2026-11-28"]) == 2
    assert "JOB_ALERTS_ENABLED" in capsys.readouterr().err


def test_the_command_refuses_a_malformed_date() -> None:
    from app import cli

    with pytest.raises(SystemExit) as exited:
        cli.main(["job-alerts-run", "--date", "28/11/2026"])
    assert exited.value.code == 2


async def test_the_lock_is_released_with_a_real_session_factory() -> None:
    """With real sessions each step may get another pooled connection; the lock must
    still be released on the connection that took it (found by the e2e test, 5.1)."""
    day = date(2099, 2, 1)  # a day no other test uses; its run row is removed below
    engine = create_async_engine(os.environ["DATABASE_URL"])
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    service = JobAlertRunService(
        sessions,
        applied=FakeAppliedJobs(),
        contacts=FakeIdentity(),
        sender=RecordingSender(),
        concurrency=1,
    )
    other = create_async_engine(os.environ["DATABASE_URL"])
    try:
        assert await service.run_now(day) is not None
        async with other.connect() as connection:
            taken = await connection.scalar(select(text(f"pg_try_advisory_lock({RUN_LOCK_KEY})")))
            assert taken is True, "the run left its advisory lock held"
            await connection.scalar(select(text(f"pg_advisory_unlock({RUN_LOCK_KEY})")))
    finally:
        async with sessions() as db:
            await db.execute(text("DELETE FROM job_alert_run WHERE business_date = :d"), {"d": day})
            await db.commit()
        await engine.dispose()
        await other.dispose()
