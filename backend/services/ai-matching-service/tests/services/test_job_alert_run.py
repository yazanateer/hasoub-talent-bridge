"""The Alert_Run's send step and the run (job-alerts 3.4).

Requirements 1.2 to 1.5, 1.7, 2.1 to 2.3, 2.5, 2.6, 4.3, 5.1 to 5.4, NFR 1.2,
NFR 2.2, against a real database. The peers are the in-memory fakes; the sender
records what each email would list. Concurrency is 1 because every session in a
test is the one rolled-back test session.
"""

import logging
from datetime import date, timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.identity import Contact
from app.models import JobAlert, JobAlertItem, JobAlertRun
from app.services.job_alert_run import JobAlertRunService, RunOutcome
from tests.conftest import requires_db
from tests.fakes import FakeAppliedJobs, FakeIdentity, RecordingSender, sessions_for
from tests.services.test_job_alert_run_discovery import candidate, pair
from tests.services.test_job_alert_settings import (
    ACCOUNT,
    NOW,
    Clock,
    add_item,
    add_setting,
    items,
)

pytestmark = [pytest.mark.integration, requires_db]

DAY = date(2026, 11, 28)
EMAIL = "dana@example.org"


class Env:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.clock = Clock()
        self.applied = FakeAppliedJobs()
        self.identity = FakeIdentity()
        self.identity.contacts[ACCOUNT] = Contact(email=EMAIL, locale="he")
        self.sender = RecordingSender()
        self.service = JobAlertRunService(
            sessions_for(db),
            applied=self.applied,
            contacts=self.identity,
            sender=self.sender,
            max_jobs=10,
            concurrency=1,
            clock=self.clock,
        )

    async def run(self, day: date = DAY) -> RunOutcome:
        self.clock.now = NOW + (day - DAY)
        return await self.service.run(day)

    async def alerts(self, account: str = ACCOUNT) -> list[JobAlert]:
        rows = await self.db.scalars(
            select(JobAlert)
            .where(JobAlert.account_identifier == account)
            .order_by(JobAlert.business_date)
            .execution_options(populate_existing=True)
        )
        return list(rows.all())

    async def set_job(self, job_id: str, status: str) -> None:
        await self.db.execute(
            text("UPDATE job_snapshot SET status = :s WHERE job_id = :j"),
            {"s": status, "j": job_id},
        )
        await self.db.commit()

    def emails(self) -> list[list[str]]:
        return [record["jobs"] for record in self.sender.sent]


@pytest.fixture
async def env(db_session: AsyncSession) -> Env:
    await candidate(db_session)
    await db_session.commit()
    return Env(db_session)


# --- one email, by score, at most ten (2.2, 2.3, 2.5, 5.1) ------------------------------


async def test_one_email_lists_every_new_job_highest_score_first(env: Env) -> None:
    for job, score in (("job-a", 71), ("job-b", 95), ("job-c", 82)):
        await pair(env.db, job)
        await env.db.execute(
            text("UPDATE match_result SET score = :s WHERE job_id = :j"), {"s": score, "j": job}
        )
    await env.db.commit()

    outcome = await env.run()

    assert env.sender.sent == [
        {
            "account": ACCOUNT,
            "day": DAY,
            "email": EMAIL,
            "jobs": ["job-b", "job-c", "job-a"],
            "more": 0,
        }
    ]
    assert outcome == RunOutcome(discovered=3, sent=1, skipped=0, failed=0)
    [alert] = await env.alerts()
    assert (alert.state, alert.business_date, alert.sent_at) == ("sent", DAY, NOW)
    assert alert.job_ids == ["job-b", "job-c", "job-a"]
    assert await items(env.db) == {"job-a": "sent", "job-b": "sent", "job-c": "sent"}
    linked = await env.db.scalars(select(JobAlertItem.job_alert_id))
    assert set(linked.all()) == {alert.id}


async def test_at_most_ten_jobs_and_the_rest_counted_and_kept(env: Env) -> None:
    for n in range(12):
        await pair(env.db, f"job-{n:02d}")
        await env.db.execute(
            text("UPDATE match_result SET score = :s WHERE job_id = :j"),
            {"s": 70 + n, "j": f"job-{n:02d}"},
        )
    await env.db.commit()

    await env.run()

    [email] = env.sender.sent
    assert email["jobs"] == [f"job-{n:02d}" for n in range(11, 1, -1)]
    assert email["more"] == 2
    left = {job: state for job, state in (await items(env.db)).items() if state == "pending"}
    assert left == {"job-00": "pending", "job-01": "pending"}

    # The two counted jobs are listed in the next email (1.2: only listed jobs were sent).
    await env.run(DAY + timedelta(days=1))
    assert env.emails()[1] == ["job-01", "job-00"]


async def test_no_alert_match_no_email(env: Env) -> None:
    await pair(env.db, "job-possible", band="Possible_Fit")
    await env.db.commit()

    outcome = await env.run()

    assert env.sender.sent == [] and await env.alerts() == []
    assert outcome.sent == 0


# --- what is never listed (1.2 to 1.5, 1.7) --------------------------------------------


async def test_applied_paused_closed_and_demoted_jobs_are_not_sent(env: Env) -> None:
    for job in ("job-ok", "job-applied", "job-paused", "job-closed", "job-demoted"):
        await pair(env.db, job)
    await env.db.commit()
    await env.service.discover()
    env.applied.applied[ACCOUNT] = {"job-applied"}
    await env.set_job("job-paused", "Paused")
    await env.set_job("job-closed", "Closed")
    await env.db.execute(
        text("UPDATE match_result SET band = 'Possible_Fit' WHERE job_id = 'job-demoted'")
    )
    await env.db.commit()

    await env.run()

    assert env.emails() == [["job-ok"]]
    assert await items(env.db) == {
        "job-ok": "sent",
        "job-applied": "applied",
        "job-paused": "pending",
        "job-closed": "pending",
        "job-demoted": "pending",
    }


async def test_a_paused_job_is_sent_when_it_reopens(env: Env) -> None:
    await pair(env.db, "job-1")
    await env.db.commit()
    await env.service.discover()
    await env.set_job("job-1", "Paused")
    await env.run()
    assert env.sender.sent == []
    # Nothing to send frees the day: no alert row is left behind (2.3).
    assert await env.alerts() == []

    await env.set_job("job-1", "Open")
    await env.run(DAY + timedelta(days=1))
    assert env.emails() == [["job-1"]]


async def test_a_job_is_never_sent_twice(env: Env) -> None:
    await pair(env.db, "job-1")
    await env.db.commit()
    await env.run()
    # Edited or rescored, still Recommended: never listed again (1.2).
    await env.db.execute(text("UPDATE match_result SET score = 99 WHERE job_id = 'job-1'"))
    await env.db.commit()

    await env.run(DAY + timedelta(days=1))
    await env.run(DAY + timedelta(days=2))

    assert env.emails() == [["job-1"]]


# --- the setting, eligibility and the account kind (1.6, 4.3, 5.4) -----------------------


async def test_off_sends_nothing_from_the_next_run(env: Env) -> None:
    await pair(env.db, "job-1")
    await env.db.commit()
    await env.service.discover()
    await add_setting(env.db, enabled=False)

    await env.run()

    assert env.sender.sent == []
    assert await items(env.db) == {"job-1": "pending"}


async def test_a_candidate_who_is_no_longer_eligible_gets_nothing(env: Env) -> None:
    await pair(env.db, "job-1")
    await env.db.commit()
    await env.service.discover()
    await env.db.execute(text("UPDATE candidate_snapshot SET lifecycle_state = 'Placed'"))
    await env.db.commit()

    await env.run()

    assert env.sender.sent == []


async def test_only_candidate_accounts_are_ever_alerted(env: Env) -> None:
    """An item for an account with no candidate snapshot (an HL_Admin, a Referrer) is ignored."""
    await pair(env.db, "job-1")
    await env.db.commit()
    await add_item(env.db, "job-1", "pending", account="acc-admin")
    await add_item(env.db, "job-1", "pending", account="acc-referrer")
    env.identity.contacts["acc-admin"] = Contact(email="admin@example.org", locale="en")

    await env.run()

    assert [record["account"] for record in env.sender.sent] == [ACCOUNT]
    assert env.identity.contact_calls == [ACCOUNT]


# --- failures, repeats and missed days (2.6, 5.2, 5.3) ----------------------------------


async def test_a_failed_send_keeps_the_jobs_for_the_next_run(env: Env) -> None:
    await pair(env.db, "job-1")
    await env.db.commit()
    env.sender.fail.add(ACCOUNT)

    outcome = await env.run()

    assert outcome.failed == 1 and env.sender.sent == []
    [alert] = await env.alerts()
    assert (alert.state, alert.sent_at, alert.job_ids) == ("failed", None, ["job-1"])
    assert await items(env.db) == {"job-1": "pending"}

    env.sender.fail.clear()
    await env.run(DAY + timedelta(days=1))
    assert env.emails() == [["job-1"]]


async def test_running_the_same_day_again_sends_nothing_more(env: Env) -> None:
    await pair(env.db, "job-1")
    await env.db.commit()
    await env.run()
    await pair(env.db, "job-2")
    await env.db.commit()

    again = await env.run()

    assert env.emails() == [["job-1"]]
    assert again.sent == 0
    # job-2 waits for tomorrow; still one alert row for today.
    assert len(await env.alerts()) == 1
    assert (await items(env.db))["job-2"] == "pending"


async def test_a_missed_day_catches_up_in_one_email(env: Env) -> None:
    await pair(env.db, "job-1")
    await env.db.commit()
    await env.service.discover()  # found on the 28th; no run that day
    await pair(env.db, "job-2")
    await env.db.commit()

    await env.run(DAY + timedelta(days=2))

    assert env.emails() == [["job-1", "job-2"]]
    [alert] = await env.alerts()
    assert alert.business_date == DAY + timedelta(days=2)


async def test_applications_unavailable_skips_the_batch_for_the_day(env: Env) -> None:
    await pair(env.db, "job-1")
    await env.db.commit()
    env.applied.available = False

    outcome = await env.run()

    assert outcome.skipped == 1 and env.sender.sent == []
    assert await env.alerts() == [] and await items(env.db) == {"job-1": "pending"}

    env.applied.available = True
    await env.run(DAY + timedelta(days=1))
    assert env.emails() == [["job-1"]]


@pytest.mark.parametrize("problem", ["identity_down", "no_contact"])
async def test_no_contact_skips_the_candidate_and_frees_the_day(env: Env, problem: str) -> None:
    await pair(env.db, "job-1")
    await env.db.commit()
    if problem == "identity_down":
        env.identity.available = False
    else:
        del env.identity.contacts[ACCOUNT]

    outcome = await env.run()

    assert outcome.skipped == 1 and env.sender.sent == []
    assert await env.alerts() == []
    assert await items(env.db) == {"job-1": "pending"}


async def test_the_run_row_adds_up_each_run_of_the_day(env: Env) -> None:
    await pair(env.db, "job-1")
    await env.db.commit()
    env.applied.available = False
    await env.run()
    env.applied.available = True
    await env.run()

    row = await env.db.scalar(
        select(JobAlertRun)
        .where(JobAlertRun.business_date == DAY)
        .execution_options(populate_existing=True)
    )
    assert row is not None
    assert (row.sent, row.skipped, row.failed) == (1, 1, 0)
    assert row.started_at == NOW and row.finished_at == NOW


async def test_logs_name_accounts_and_counts_only(
    env: Env, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    await pair(env.db, "job-1")
    await env.db.commit()
    env.sender.fail.add(ACCOUNT)

    await env.run()

    assert "job alert run 2026-11-28" in caplog.text
    assert EMAIL not in caplog.text and "Dana" not in caplog.text


async def test_counts_of_two_runs_on_one_day_add_up(env: Env) -> None:
    """A second run the same day adds its own sends to the run row."""
    await candidate(env.db, "acc-2", "rec-2")
    await pair(env.db, "job-1")
    await pair(env.db, "job-1", record="rec-2", new_job=False)
    await env.db.commit()
    await env.run()  # acc-2 has no contact yet: skipped

    env.identity.contacts["acc-2"] = Contact(email="rami@example.org", locale="ar")
    await env.run()

    assert [record["account"] for record in env.sender.sent] == [ACCOUNT, "acc-2"]
    row = await env.db.scalar(
        select(JobAlertRun)
        .where(JobAlertRun.business_date == DAY)
        .execution_options(populate_existing=True)
    )
    assert row is not None and (row.sent, row.skipped, row.failed) == (2, 1, 0)
