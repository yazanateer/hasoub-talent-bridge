"""JobAlertSettingService against a real database (job-alerts 2.4).

Requirements 4.1 to 4.6, 6.1 to 6.3, NFR 2.1. Rows are written in SQL so each
test states exactly the snapshots, jobs and matches it needs.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import JobAlert, JobAlertItem, JobAlertSetting
from app.services.errors import Forbidden, NotFound
from app.services.job_alert_settings import (
    JobAlertSettingService,
    StopOutcome,
    ensure_setting_row,
)
from app.services.job_alert_token import sign_stop_token
from app.services.session import Role, Session
from tests.conftest import requires_db

pytestmark = [pytest.mark.integration, requires_db]

NOW = datetime(2026, 11, 28, 7, 0, tzinfo=UTC)
SECRET = "test-stop-link-secret"
ACCOUNT = "acc-candidate"
RECORD = "rec-candidate"
ME = Session(account_identifier=ACCOUNT, role=Role.CANDIDATE)
ADMIN = Session(account_identifier="acc-admin", role=Role.HL_ADMIN)
REFERRER = Session(account_identifier="acc-referrer", role=Role.REFERRER)


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now


async def add_snapshot(
    db: AsyncSession,
    record_id: str = RECORD,
    account: str = ACCOUNT,
    state: str = "Approved_Active",
) -> None:
    await db.execute(
        text(
            "INSERT INTO candidate_snapshot (record_id, account_identifier, lifecycle_state, "
            "eligible, facts_version_id, profile, facts, skills, search_text, embedding, "
            "notes_fingerprint, synced_at) VALUES (:r, :a, :s, true, 'facts-v1', '{}', '{}', "
            "'{}', '', array_fill(0.01::real, ARRAY[1024])::vector, 'none', now())"
        ),
        {"r": record_id, "a": account, "s": state},
    )


async def add_job(db: AsyncSession, job_id: str, status: str = "Open") -> None:
    await db.execute(
        text(
            "INSERT INTO job_snapshot (job_id, version, status, title, company_name, location, "
            "description, required_skills, nice_to_have_skills, embedding, synced_at) "
            "VALUES (:j, 1, :s, 'Engineer', 'Acme (invented)', 'Haifa', '', '{}', '{}', "
            "array_fill(0.01::real, ARRAY[1024])::vector, now())"
        ),
        {"j": job_id, "s": status},
    )


async def add_match(
    db: AsyncSession,
    job_id: str,
    *,
    record_id: str = RECORD,
    band: str = "Recommended",
    stale: bool = False,
    score: int = 80,
) -> None:
    await db.execute(
        text(
            "INSERT INTO match_result (id, record_id, job_id, score, band, explanation, "
            "components, facts_version_id, job_version, notes_fingerprint, stale, computed_at, "
            "failure_count) VALUES (gen_random_uuid(), :r, :j, :sc, CAST(:b AS match_band), "
            "'{}', '{}', 'facts-v1', 1, 'none', :st, now(), 0)"
        ),
        {"r": record_id, "j": job_id, "b": band, "st": stale, "sc": score},
    )


async def add_setting(db: AsyncSession, enabled: bool, account: str = ACCOUNT) -> None:
    db.add(
        JobAlertSetting(
            account_identifier=account,
            record_id=RECORD if account == ACCOUNT else f"rec-{account}",
            enabled=enabled,
            changed_at=NOW - timedelta(days=3),
            created_at=NOW - timedelta(days=30),
        )
    )
    await db.commit()


async def add_item(db: AsyncSession, job_id: str, state: str, account: str = ACCOUNT) -> None:
    db.add(
        JobAlertItem(
            account_identifier=account,
            job_id=job_id,
            state=state,
            discovered_at=NOW - timedelta(days=1),
        )
    )
    await db.commit()


async def items(db: AsyncSession, account: str = ACCOUNT) -> dict[str, str]:
    rows = await db.execute(
        select(JobAlertItem.job_id, JobAlertItem.state).where(
            JobAlertItem.account_identifier == account
        )
    )
    return {job_id: state for job_id, state in rows.all()}


async def setting(db: AsyncSession, account: str = ACCOUNT) -> JobAlertSetting | None:
    return await db.scalar(
        select(JobAlertSetting)
        .where(JobAlertSetting.account_identifier == account)
        .execution_options(populate_existing=True)
    )


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def service(db_session: AsyncSession, clock: Clock) -> JobAlertSettingService:
    return JobAlertSettingService(db_session, link_secret=SECRET, clock=clock)


def token(account: str = ACCOUNT, **overrides: Any) -> str:
    values: dict[str, Any] = {"secret": SECRET, "now": NOW, "ttl_days": 90, **overrides}
    return sign_stop_token(account, **values)


# --- get_own / set_own (4.1, 4.3, 4.4) ------------------------------------------------


async def test_no_row_reads_as_on(service: JobAlertSettingService) -> None:
    assert (await service.get_own(ME)).enabled is True


async def test_a_stored_setting_is_read_back(
    db_session: AsyncSession, service: JobAlertSettingService
) -> None:
    await add_setting(db_session, enabled=False)
    assert (await service.get_own(ME)).enabled is False


async def test_turning_off_creates_the_row_for_the_callers_own_record(
    db_session: AsyncSession, service: JobAlertSettingService
) -> None:
    await add_snapshot(db_session)
    await db_session.commit()

    assert (await service.set_own(ME, False)).enabled is False

    row = await setting(db_session)
    assert row is not None
    assert (row.record_id, row.enabled, row.changed_at) == (RECORD, False, NOW)


async def test_no_snapshot_yet_is_not_found_and_writes_nothing(
    db_session: AsyncSession, service: JobAlertSettingService
) -> None:
    with pytest.raises(NotFound):
        await service.set_own(ME, False)
    assert await setting(db_session) is None


async def test_off_then_on_suppresses_only_the_current_new_recommended_pairs(
    db_session: AsyncSession, service: JobAlertSettingService, clock: Clock
) -> None:
    await add_snapshot(db_session)
    await add_snapshot(db_session, record_id="rec-other", account="acc-other")
    for job in ("new", "pending", "sent", "applied", "possible", "stale", "closed", "theirs"):
        await add_job(db_session, f"job-{job}", status="Closed" if job == "closed" else "Open")
    for job in ("new", "pending", "sent", "applied", "closed"):
        await add_match(db_session, f"job-{job}")
    await add_match(db_session, "job-possible", band="Possible_Fit")
    await add_match(db_session, "job-stale", stale=True)
    await add_match(db_session, "job-theirs", record_id="rec-other")
    await db_session.commit()
    await add_setting(db_session, enabled=False)
    for job, state in (("pending", "pending"), ("sent", "sent"), ("applied", "applied")):
        await add_item(db_session, f"job-{job}", state)

    clock.now = NOW + timedelta(hours=2)
    assert (await service.set_own(ME, True)).enabled is True

    assert await items(db_session) == {
        "job-new": "suppressed",  # matched while off: never sent (4.4)
        "job-pending": "pending",  # found before: keeps waiting
        "job-sent": "sent",
        "job-applied": "applied",
    }
    assert await items(db_session, "acc-other") == {}
    row = await setting(db_session)
    assert row is not None and row.enabled and row.changed_at == clock.now


async def test_on_while_already_on_hides_nothing(
    db_session: AsyncSession, service: JobAlertSettingService
) -> None:
    """A new pair waiting for the next run must not be suppressed by a repeated "on"."""
    await add_snapshot(db_session)
    await add_job(db_session, "job-new")
    await add_match(db_session, "job-new")
    await db_session.commit()
    await add_setting(db_session, enabled=True)

    await service.set_own(ME, True)

    assert await items(db_session) == {}
    row = await setting(db_session)
    assert row is not None and row.changed_at == NOW - timedelta(days=3)


async def test_on_with_no_row_creates_it_and_hides_nothing(
    db_session: AsyncSession, service: JobAlertSettingService
) -> None:
    await add_snapshot(db_session)
    await add_job(db_session, "job-new")
    await add_match(db_session, "job-new")
    await db_session.commit()

    await service.set_own(ME, True)

    row = await setting(db_session)
    assert row is not None and row.enabled
    assert await items(db_session) == {}


async def test_off_twice_keeps_the_first_change_time(
    db_session: AsyncSession, service: JobAlertSettingService, clock: Clock
) -> None:
    await add_snapshot(db_session)
    await db_session.commit()
    await service.set_own(ME, False)
    clock.now = NOW + timedelta(hours=1)
    await service.set_own(ME, False)
    row = await setting(db_session)
    assert row is not None and row.changed_at == NOW


@pytest.mark.parametrize("session", [ADMIN, REFERRER], ids=["hl_admin", "referrer"])
async def test_only_a_candidate_reads_or_changes_an_own_setting(
    db_session: AsyncSession, service: JobAlertSettingService, session: Session
) -> None:
    with pytest.raises(Forbidden):
        await service.get_own(session)
    with pytest.raises(Forbidden):
        await service.set_own(session, False)
    assert await db_session.scalar(select(JobAlertSetting.account_identifier)) is None


# --- stop (4.2, 4.5) ---------------------------------------------------------------


async def test_a_valid_link_turns_alerts_off_and_again_is_still_stopped(
    db_session: AsyncSession, service: JobAlertSettingService, clock: Clock
) -> None:
    await add_setting(db_session, enabled=True)
    clock.now = NOW + timedelta(days=1)

    assert await service.stop(token()) is StopOutcome.STOPPED
    row = await setting(db_session)
    assert row is not None and not row.enabled and row.changed_at == clock.now

    clock.now = NOW + timedelta(days=2)
    assert await service.stop(token()) is StopOutcome.STOPPED
    row = await setting(db_session)
    assert row is not None and row.changed_at == NOW + timedelta(days=1)


async def test_a_valid_link_with_no_row_creates_it_off(
    db_session: AsyncSession, service: JobAlertSettingService
) -> None:
    await add_snapshot(db_session)
    await db_session.commit()
    assert await service.stop(token()) is StopOutcome.STOPPED
    row = await setting(db_session)
    assert row is not None and (row.record_id, row.enabled) == (RECORD, False)


@pytest.mark.parametrize(
    "case", ["altered", "expired", "other_secret", "garbage", "unknown_account"]
)
async def test_a_bad_link_changes_nothing(
    db_session: AsyncSession, service: JobAlertSettingService, clock: Clock, case: str
) -> None:
    await add_setting(db_session, enabled=True)
    link = {
        "altered": token()[:-3] + "AAA",
        "expired": token(ttl_days=1),
        "other_secret": token(secret="another-secret"),
        "garbage": "not-a-token",
        "unknown_account": token("acc-nobody"),
    }[case]
    if case == "expired":
        clock.now = NOW + timedelta(days=1)

    assert await service.stop(link) is StopOutcome.INVALID

    row = await setting(db_session)
    assert row is not None and row.enabled
    assert await setting(db_session, "acc-nobody") is None


@pytest.mark.parametrize("secret", [None, "", "  "])
async def test_no_configured_secret_makes_every_link_invalid(
    db_session: AsyncSession, secret: str | None
) -> None:
    await add_setting(db_session, enabled=True)
    service = JobAlertSettingService(db_session, link_secret=secret, clock=Clock())
    assert await service.stop(token()) is StopOutcome.INVALID
    row = await setting(db_session)
    assert row is not None and row.enabled


# --- HL_Admin (6.1, 6.2) -------------------------------------------------------------


async def _alert(db: AsyncSession, day: int, state: str, sent: datetime | None) -> None:
    db.add(
        JobAlert(
            id=uuid.uuid4(),
            account_identifier=ACCOUNT,
            business_date=(NOW - timedelta(days=day)).date(),
            state=state,
            created_at=NOW - timedelta(days=day),
            sent_at=sent,
        )
    )
    await db.commit()


async def test_admin_reads_the_setting_and_the_last_sent_alert(
    db_session: AsyncSession, service: JobAlertSettingService
) -> None:
    await add_snapshot(db_session)
    await db_session.commit()
    await add_setting(db_session, enabled=False)
    await _alert(db_session, 5, "sent", NOW - timedelta(days=5))
    await _alert(db_session, 2, "sent", NOW - timedelta(days=2))
    await _alert(db_session, 1, "failed", None)
    await _alert(db_session, 0, "preparing", None)

    found = await service.get_for_admin(ADMIN, RECORD)

    assert (found.enabled, found.last_sent_at) == (False, NOW - timedelta(days=2))


async def test_admin_sees_on_and_never_sent_when_nothing_is_stored(
    db_session: AsyncSession, service: JobAlertSettingService
) -> None:
    await add_snapshot(db_session)
    await db_session.commit()
    found = await service.get_for_admin(ADMIN, RECORD)
    assert (found.enabled, found.last_sent_at) == (True, None)


async def test_admin_finds_the_record_through_the_setting_without_a_snapshot(
    db_session: AsyncSession, service: JobAlertSettingService
) -> None:
    await add_setting(db_session, enabled=False)
    assert (await service.get_for_admin(ADMIN, RECORD)).enabled is False


async def test_an_unknown_record_is_not_found(service: JobAlertSettingService) -> None:
    with pytest.raises(NotFound):
        await service.get_for_admin(ADMIN, "rec-unknown")


@pytest.mark.parametrize("session", [ME, REFERRER], ids=["candidate", "referrer"])
async def test_only_hl_admin_reads_a_candidates_alerts(
    db_session: AsyncSession, service: JobAlertSettingService, session: Session
) -> None:
    await add_snapshot(db_session)
    await db_session.commit()
    with pytest.raises(Forbidden):
        await service.get_for_admin(session, RECORD)


# --- ensure_row (4.6) ------------------------------------------------------------------


async def test_ensure_row_creates_on_and_never_changes_a_row(
    db_session: AsyncSession, service: JobAlertSettingService
) -> None:
    await service.ensure_row(ACCOUNT, RECORD)
    await db_session.commit()
    row = await setting(db_session)
    assert row is not None and row.enabled and row.created_at == NOW

    row.enabled = False
    await db_session.commit()
    await ensure_setting_row(
        db_session, account_identifier=ACCOUNT, record_id="rec-new", at=NOW + timedelta(days=1)
    )
    await db_session.commit()
    row = await setting(db_session)
    assert row is not None and (row.enabled, row.record_id) == (False, RECORD)
