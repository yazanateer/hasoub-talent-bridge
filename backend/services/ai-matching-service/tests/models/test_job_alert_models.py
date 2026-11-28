"""Job-alert tables (job-alerts 2.2; requirements 1.2, 2.1, 5.1, 5.3).

The database itself refuses a second Job_Alert for one account on one business day
and any state outside the design's lists; these are what the run relies on when it
is started twice (5.3).
"""

import uuid
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    ALERT_STATES,
    BASELINE_DATE,
    ITEM_STATES,
    JobAlert,
    JobAlertItem,
    JobAlertRun,
    JobAlertSetting,
)
from tests.conftest import requires_db

pytestmark = [pytest.mark.integration, requires_db]

NOW = datetime(2026, 11, 28, 7, 0, tzinfo=UTC)
DAY = date(2026, 11, 28)


def _alert(account: str = "acc-1", day: date = DAY, state: str = "preparing") -> JobAlert:
    return JobAlert(
        id=uuid.uuid4(), account_identifier=account, business_date=day, state=state, created_at=NOW
    )


def _item(job: str = "job-1", state: str = "pending", account: str = "acc-1") -> JobAlertItem:
    return JobAlertItem(account_identifier=account, job_id=job, state=state, discovered_at=NOW)


async def _refused(db: AsyncSession, row: object, constraint: str) -> None:
    db.add(row)
    with pytest.raises(IntegrityError) as caught:
        await db.flush()
    assert constraint in str(caught.value.orig)
    await db.rollback()


def test_the_state_lists_are_the_designs() -> None:
    assert ITEM_STATES == ("pending", "sent", "suppressed", "applied")
    assert ALERT_STATES == ("preparing", "sent", "failed")
    assert date(1, 1, 1) == BASELINE_DATE


async def test_one_alert_per_account_per_business_day(db_session: AsyncSession) -> None:
    db_session.add(_alert())
    await db_session.commit()

    await _refused(db_session, _alert(), "uq_job_alert_account_day")

    # Another day, or another account on the same day, is fine.
    db_session.add_all([_alert(day=date(2026, 11, 29)), _alert(account="acc-2")])
    await db_session.commit()
    count = await db_session.scalar(text("SELECT count(*) FROM job_alert"))
    assert count == 3


@pytest.mark.parametrize("state", ["", "Pending", "queued", "failed", "deleted"])
async def test_an_item_state_outside_the_list_is_refused(
    db_session: AsyncSession, state: str
) -> None:
    await _refused(db_session, _item(state=state), "ck_job_alert_item_state")


@pytest.mark.parametrize("state", ["", "Sent", "pending", "cancelled"])
async def test_an_alert_state_outside_the_list_is_refused(
    db_session: AsyncSession, state: str
) -> None:
    await _refused(db_session, _alert(state=state), "ck_job_alert_state")


async def test_every_listed_state_is_accepted(db_session: AsyncSession) -> None:
    db_session.add_all(_item(job=f"job-{state}", state=state) for state in ITEM_STATES)
    db_session.add_all(_alert(account=f"acc-{state}", state=state) for state in ALERT_STATES)
    await db_session.commit()


async def test_a_pair_is_stored_once(db_session: AsyncSession) -> None:
    """The (account, job) key is what keeps a job from being sent twice (1.2)."""
    db_session.add(_item())
    await db_session.commit()
    db_session.add(_item(state="sent"))
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


async def test_removing_an_alert_keeps_its_items(db_session: AsyncSession) -> None:
    alert = _alert()
    db_session.add(alert)
    await db_session.flush()
    item = _item()
    item.job_alert_id = alert.id
    db_session.add(item)
    await db_session.commit()

    await db_session.execute(text("DELETE FROM job_alert WHERE id = :id"), {"id": alert.id})
    await db_session.commit()

    kept = await db_session.scalar(
        select(JobAlertItem.job_alert_id).where(JobAlertItem.job_id == "job-1")
    )
    assert kept is None
    assert (
        await db_session.scalar(text("SELECT state FROM job_alert_item WHERE job_id = 'job-1'"))
        == "pending"
    )


async def test_an_item_cannot_point_at_a_missing_alert(db_session: AsyncSession) -> None:
    item = _item()
    item.job_alert_id = uuid.uuid4()
    db_session.add(item)
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


async def test_defaults_for_listed_jobs_and_run_counts(db_session: AsyncSession) -> None:
    db_session.add(_alert())
    db_session.add(JobAlertRun(business_date=BASELINE_DATE, started_at=NOW))
    db_session.add(
        JobAlertSetting(
            account_identifier="acc-1",
            record_id="rec-1",
            enabled=True,
            changed_at=NOW,
            created_at=NOW,
        )
    )
    await db_session.commit()

    assert await db_session.scalar(select(JobAlert.job_ids)) == []
    run = await db_session.scalar(
        text("SELECT row(sent, skipped, failed, finished_at IS NULL)::text FROM job_alert_run")
    )
    assert run == "(0,0,0,t)"
