"""Baseline and discovery of the Alert_Run (job-alerts 3.2).

Requirements 1.1, 1.2, 1.3, 1.5 to 1.8, 4.4, 4.6, against a real database. The
snapshot, job and match rows are written in SQL by the helpers of the setting
tests, so each test states exactly the pairs it needs.
"""

from datetime import timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import BASELINE_DATE, JobAlertItem, JobAlertRun
from app.services.job_alert_run import JobAlertRunService
from tests.conftest import requires_db
from tests.fakes import FakeAppliedJobs, FakeIdentity, RecordingSender, sessions_for
from tests.services.test_job_alert_settings import (
    ACCOUNT,
    NOW,
    RECORD,
    Clock,
    add_item,
    add_job,
    add_match,
    add_setting,
    add_snapshot,
    items,
)

pytestmark = [pytest.mark.integration, requires_db]


@pytest.fixture
def clock() -> Clock:
    return Clock()


def service(db: AsyncSession, clock: Clock) -> JobAlertRunService:
    return JobAlertRunService(
        sessions_for(db),
        applied=FakeAppliedJobs(),
        contacts=FakeIdentity(),
        sender=RecordingSender(),
        clock=clock,
    )


@pytest.fixture
def run(db_session: AsyncSession, clock: Clock) -> JobAlertRunService:
    return service(db_session, clock)


async def candidate(
    db: AsyncSession,
    account: str = ACCOUNT,
    record: str = RECORD,
    state: str = "Approved_Active",
    *,
    facts: bool = True,
    eligible: bool = True,
) -> None:
    await add_snapshot(db, record_id=record, account=account, state=state)
    if not facts or not eligible:
        await db.execute(
            text(
                "UPDATE candidate_snapshot SET facts_version_id = :f, eligible = :e "
                "WHERE record_id = :r"
            ),
            {"f": "facts-v1" if facts else None, "e": eligible, "r": record},
        )


async def pair(
    db: AsyncSession,
    job: str,
    *,
    record: str = RECORD,
    band: str = "Recommended",
    stale: bool = False,
    status: str = "Open",
    new_job: bool = True,
) -> None:
    if new_job:
        await add_job(db, job, status=status)
    await add_match(db, job, record_id=record, band=band, stale=stale)


async def baseline_row(db: AsyncSession) -> JobAlertRun | None:
    return await db.scalar(
        select(JobAlertRun)
        .where(JobAlertRun.business_date == BASELINE_DATE)
        .execution_options(populate_existing=True)
    )


# --- baseline (1.8) -------------------------------------------------------------------


async def test_baseline_suppresses_every_pair_on_a_job_open_now(
    db_session: AsyncSession, run: JobAlertRunService
) -> None:
    await candidate(db_session)
    await candidate(db_session, "acc-placed", "rec-placed", "Placed")
    await pair(db_session, "job-rec")
    await pair(db_session, "job-possible", band="Possible_Fit")
    await pair(db_session, "job-stale", stale=True)
    await pair(db_session, "job-closed", status="Closed")
    await pair(db_session, "job-paused", status="Paused")
    await pair(db_session, "job-rec", record="rec-placed", new_job=False)
    await db_session.commit()

    assert await run.baseline() == 4

    assert await items(db_session) == {
        "job-rec": "suppressed",
        "job-possible": "suppressed",  # may turn Recommended later: still a pre-launch job
        "job-stale": "suppressed",
    }
    assert await items(db_session, "acc-placed") == {"job-rec": "suppressed"}
    row = await baseline_row(db_session)
    assert row is not None
    assert (row.started_at, row.finished_at, row.sent, row.skipped) == (NOW, NOW, 0, 4)


async def test_baseline_runs_once(
    db_session: AsyncSession, run: JobAlertRunService, clock: Clock
) -> None:
    await candidate(db_session)
    await pair(db_session, "job-1")
    await db_session.commit()
    assert await run.baseline() == 1

    await pair(db_session, "job-2")
    await db_session.commit()
    clock.now = NOW + timedelta(days=1)
    other = service(db_session, clock)

    assert await other.baseline() == 0
    assert await items(db_session) == {"job-1": "suppressed"}
    row = await baseline_row(db_session)
    assert row is not None and row.started_at == NOW


async def test_baseline_never_changes_an_existing_item(
    db_session: AsyncSession, run: JobAlertRunService
) -> None:
    await candidate(db_session)
    await pair(db_session, "job-1")
    await db_session.commit()
    await add_item(db_session, "job-1", "pending")

    assert await run.baseline() == 0
    assert await items(db_session) == {"job-1": "pending"}


# --- discover (1.1 to 1.3, 1.5, 1.6) -----------------------------------------------------


async def test_discovers_only_new_recommended_pairs_on_open_jobs(
    db_session: AsyncSession, run: JobAlertRunService
) -> None:
    await candidate(db_session)
    await pair(db_session, "job-rec")
    await pair(db_session, "job-possible", band="Possible_Fit")
    await pair(db_session, "job-stretch", band="Stretch")
    await pair(db_session, "job-stale", stale=True)
    await pair(db_session, "job-closed", status="Closed")
    await pair(db_session, "job-paused", status="Paused")
    await db_session.commit()

    assert await run.discover() == 1
    assert await items(db_session) == {"job-rec": "pending"}
    stored = await db_session.scalar(select(JobAlertItem.discovered_at))
    assert stored == NOW


@pytest.mark.parametrize(
    ("state", "facts", "eligible"),
    [
        ("Registered", True, True),
        ("Under_Review", True, True),
        ("One_on_One_Scheduled", True, True),
        ("Placed", True, True),
        ("Declined", True, False),
        ("Approved_Active", False, False),  # CV no longer confirmed
        ("Approved_Active", False, True),  # flag set, facts gone: still not eligible
        ("Approved_Active", True, False),
    ],
)
async def test_a_candidate_who_is_not_eligible_gets_no_item(
    db_session: AsyncSession, run: JobAlertRunService, state: str, facts: bool, eligible: bool
) -> None:
    await candidate(db_session, state=state, facts=facts, eligible=eligible)
    await pair(db_session, "job-1")
    await db_session.commit()

    assert await run.discover() == 0
    assert await items(db_session) == {}


@pytest.mark.parametrize(
    ("enabled", "expected"), [(None, "pending"), (True, "pending"), (False, "suppressed")]
)
async def test_the_setting_decides_pending_or_suppressed(
    db_session: AsyncSession, run: JobAlertRunService, enabled: bool | None, expected: str
) -> None:
    await candidate(db_session)
    await pair(db_session, "job-1")
    await db_session.commit()
    if enabled is not None:
        await add_setting(db_session, enabled=enabled)

    await run.discover()

    assert await items(db_session) == {"job-1": expected}


@pytest.mark.parametrize("state", ["pending", "sent", "suppressed", "applied"])
async def test_an_existing_item_is_never_changed(
    db_session: AsyncSession, run: JobAlertRunService, state: str
) -> None:
    await candidate(db_session)
    await pair(db_session, "job-1")
    await db_session.commit()
    await add_item(db_session, "job-1", state)
    before = await db_session.scalar(select(JobAlertItem.discovered_at))

    assert await run.discover() == 0

    assert await items(db_session) == {"job-1": state}
    assert await db_session.scalar(select(JobAlertItem.discovered_at)) == before


async def test_discovering_twice_adds_nothing_the_second_time(
    db_session: AsyncSession, run: JobAlertRunService
) -> None:
    await candidate(db_session)
    await pair(db_session, "job-1")
    await pair(db_session, "job-2")
    await db_session.commit()
    assert await run.discover() == 2
    assert await run.discover() == 0


async def test_each_candidate_gets_their_own_items(
    db_session: AsyncSession, run: JobAlertRunService
) -> None:
    await candidate(db_session)
    await candidate(db_session, "acc-2", "rec-2")
    await pair(db_session, "job-1")
    await pair(db_session, "job-1", record="rec-2", new_job=False)
    await pair(db_session, "job-2", record="rec-2")
    await db_session.commit()
    await add_setting(db_session, enabled=False, account="acc-2")

    assert await run.discover() == 3
    assert await items(db_session) == {"job-1": "pending"}
    assert await items(db_session, "acc-2") == {"job-1": "suppressed", "job-2": "suppressed"}


# --- baseline then discover (1.7, 1.8) ----------------------------------------------------


async def test_after_the_baseline_only_later_pairs_are_discovered(
    db_session: AsyncSession, run: JobAlertRunService
) -> None:
    await candidate(db_session)
    await pair(db_session, "job-before")
    await db_session.commit()
    await run.baseline()

    await pair(db_session, "job-after")
    await db_session.commit()
    assert await run.discover() == 1

    assert await items(db_session) == {"job-before": "suppressed", "job-after": "pending"}


async def test_a_job_paused_at_the_baseline_is_new_when_it_reopens(
    db_session: AsyncSession, run: JobAlertRunService
) -> None:
    await candidate(db_session)
    await pair(db_session, "job-paused", status="Paused")
    await db_session.commit()
    await run.baseline()
    assert await items(db_session) == {}

    await db_session.execute(
        text("UPDATE job_snapshot SET status = 'Open' WHERE job_id = 'job-paused'")
    )
    await db_session.commit()
    assert await run.discover() == 1
    assert await items(db_session) == {"job-paused": "pending"}
