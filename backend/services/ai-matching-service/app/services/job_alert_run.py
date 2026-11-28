"""The daily Alert_Run (job-alerts design "Run, step by step").

``baseline`` (1.8) and ``discover`` (1.1 to 1.3, 1.6, 4.4) touch only this
service's tables. ``run(day)`` is steps 4 to 6: discover, then for every
candidate with pending items, in batches of 100, check applications, claim the
day's alert row, pick the jobs, read the contact, send, and record the result.

Every step opens its own short session; no transaction stays open across a call
to application-service, identity-service or the email engine (the convention of
the other services). The unique (account, business date) alert row is what keeps
it to one email a day, even when a run is started twice or two instances race
(2.1, 5.3). Items only ever leave ``pending``: a job sent once is never sent
again (1.2), and a failed send leaves its jobs pending for the next run (5.2).

No new scoring and no model call: everything comes from stored Matches (NFR 1.2).
Logs carry account identifiers and counts only, never an email or a name (NFR 2.2).
"""

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable, Iterable, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from sqlalchemy import Select, and_, case, delete, func, literal, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.applications import AppliedJobsUnavailableError
from app.clients.identity import Contact, IdentityUnavailableError
from app.clients.jobs import OPEN_STATUS
from app.models.candidate_snapshot import CandidateSnapshot
from app.models.job_alert import (
    BASELINE_DATE,
    JobAlert,
    JobAlertItem,
    JobAlertRun,
    JobAlertSetting,
)
from app.models.job_snapshot import JobSnapshot
from app.models.match_result import MatchResult
from app.models.matching_enums import Band
from app.services.job_alert_email import AlertJob
from app.services.job_alert_rules import business_date, choose_jobs, run_is_due
from app.services.matching import APPROVED_ACTIVE

logger = logging.getLogger(__name__)

Clock = Callable[[], datetime]
SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]
BATCH_SIZE = 100
# pg_try_advisory_lock key of the Alert_Run: one instance runs it at a time (5.3).
# The bytes of "jobalert" as a signed 64-bit integer.
RUN_LOCK_KEY = int.from_bytes(b"jobalert", "big", signed=True)
_ITEM_COLUMNS = ["account_identifier", "job_id", "state", "discovered_at"]


class AppliedJobs(Protocol):
    async def applied_jobs(self, account_ids: Iterable[str]) -> dict[str, set[str]]: ...


class Contacts(Protocol):
    async def get_contact(self, account_identifier: str) -> Contact | None: ...


class AlertSender(Protocol):
    async def send(
        self,
        *,
        account_identifier: str,
        business_date: date,
        contact: Contact,
        jobs: Sequence[AlertJob],
        more_count: int,
    ) -> bool: ...


@dataclass(frozen=True)
class RunOutcome:
    """What one run did. ``skipped``: a peer was down or the contact was unavailable."""

    discovered: int
    sent: int
    skipped: int
    failed: int


@dataclass(frozen=True)
class _ScoredJob:
    job_id: str
    score: float
    alert_job: AlertJob


def _eligible() -> list[Any]:
    """Approved_Active with confirmed facts (1.6); the same rule as ``is_eligible``."""
    return [
        CandidateSnapshot.lifecycle_state == APPROVED_ACTIVE,
        CandidateSnapshot.eligible.is_(True),
        CandidateSnapshot.facts_version_id.is_not(None),
    ]


def _still_an_alert_match() -> list[Any]:
    """Still Recommended, not stale and on an Open job (1.3, 1.5)."""
    return [
        MatchResult.band == Band.RECOMMENDED,
        MatchResult.stale.is_(False),
        JobSnapshot.status == OPEN_STATUS,
    ]


class JobAlertRunService:
    def __init__(
        self,
        sessions: SessionFactory,
        *,
        applied: AppliedJobs,
        contacts: Contacts,
        sender: AlertSender,
        max_jobs: int = 10,
        concurrency: int = 10,
        clock: Clock = lambda: datetime.now(UTC),
    ) -> None:
        self._sessions = sessions
        self._applied = applied
        self._contacts = contacts
        self._sender = sender
        self._max_jobs = max_jobs
        self._concurrency = concurrency
        self._clock = clock

    # --- the tick (design "Run, step by step", steps 1 to 3) ----------------------------

    async def tick(self, *, timezone: ZoneInfo, run_time: time) -> RunOutcome | None:
        """Run the baseline once, then today's run when it is due; None when nothing ran.

        Only the instance that takes the advisory lock goes on; another one ticking
        at the same moment skips (5.3). The run is due from ``run_time`` local time
        until that day's run has finished, so a late start still runs the day (2.4,
        2.6). The lock is a session lock on a connection of its own, held for the
        whole tick and released before it returns.
        """
        now = self._clock()

        async def due_run() -> RunOutcome | None:
            await self.baseline()
            day = business_date(now, timezone)
            if not run_is_due(now, timezone, run_time, await self._finished(day)):
                return None
            return await self.run(day)

        return await self._locked(due_run)

    async def run_now(self, day: date, *, baseline: bool = False) -> RunOutcome | None:
        """Run ``day`` now, whatever the time (the operator command ``job-alerts-run``).

        Under the same advisory lock as the tick, so it never races a dispatcher;
        None when another run holds the lock. ``baseline`` runs the one-time
        baseline first (a no-op once done). Repeating a day sends nothing more
        (5.3), so a missed or failed day can be run again safely.
        """

        async def forced_run() -> RunOutcome:
            if baseline:
                await self.baseline()
            return await self.run(day)

        return await self._locked(forced_run)

    async def _locked[T](self, work: Callable[[], Awaitable[T]]) -> T | None:
        """``work`` under the run's advisory lock, on a connection of its own; None if taken.

        The lock is a session lock: it belongs to the connection that took it. So it
        is released on that same connection before the session ends its transaction;
        ending it first would hand the connection back to the pool still holding the
        lock, and the release would run on another connection and do nothing.
        """
        async with self._sessions() as lock:
            if not await lock.scalar(select(func.pg_try_advisory_lock(RUN_LOCK_KEY))):
                await lock.rollback()
                return None
            try:
                return await work()
            finally:
                await _release(lock)

    async def _finished(self, day: date) -> bool:
        async with self._sessions() as db:
            finished_at = await db.scalar(
                select(JobAlertRun.finished_at).where(JobAlertRun.business_date == day)
            )
        return finished_at is not None

    # --- baseline (1.8) -----------------------------------------------------------------

    async def baseline(self) -> int:
        """Mark every pair on a job open now as never to send; once only (1.8).

        Every stored Match on an Open job counts, in any band and stale or not: a
        pair that is Possible fit today and Recommended tomorrow is still a job that
        was open when alerts were switched on. Runs in one transaction with its
        ``job_alert_run`` row, which a second caller finds and skips. Returns the
        number of items suppressed (0 when the baseline had already run).
        """
        now = self._clock()
        async with self._sessions() as db:
            try:
                claimed = await db.execute(
                    insert(JobAlertRun)
                    .values(business_date=BASELINE_DATE, started_at=now)
                    .on_conflict_do_nothing(index_elements=[JobAlertRun.business_date])
                    .returning(JobAlertRun.business_date)
                )
                if claimed.first() is None:
                    await db.rollback()
                    return 0
                pairs = (
                    select(
                        CandidateSnapshot.account_identifier,
                        MatchResult.job_id,
                        literal("suppressed"),
                        literal(now),
                    )
                    .join(MatchResult, MatchResult.record_id == CandidateSnapshot.record_id)
                    .join(JobSnapshot, JobSnapshot.job_id == MatchResult.job_id)
                    .where(JobSnapshot.status == OPEN_STATUS)
                )
                inserted = await _insert_items(db, pairs)
                # The baseline sends nothing; its suppressed pairs are counted as skipped.
                await db.execute(
                    update(JobAlertRun)
                    .where(JobAlertRun.business_date == BASELINE_DATE)
                    .values(finished_at=now, skipped=inserted)
                )
                await db.commit()
            except Exception:
                await db.rollback()
                raise
        return inserted

    # --- discover (1.1 to 1.3, 1.5, 1.6, 4.4, 4.6) --------------------------------------

    async def discover(self) -> int:
        """Add an item for every new Alert_Match (1.1): ``pending``, or ``suppressed`` when off.

        A pair qualifies when its Match is Recommended and not stale (1.3), its job
        is Open (1.5) and its candidate is Approved_Active with confirmed facts
        (1.6). No setting row counts as on (4.6). Pairs that already have an item
        are left as they are (1.2, 4.4). Returns the number of items added.
        """
        now = self._clock()
        state = case(
            (JobAlertSetting.enabled.is_(False), literal("suppressed")),
            else_=literal("pending"),
        )
        pairs = (
            select(
                CandidateSnapshot.account_identifier,
                MatchResult.job_id,
                state,
                literal(now),
            )
            .join(MatchResult, MatchResult.record_id == CandidateSnapshot.record_id)
            .join(JobSnapshot, JobSnapshot.job_id == MatchResult.job_id)
            .outerjoin(
                JobAlertSetting,
                JobAlertSetting.account_identifier == CandidateSnapshot.account_identifier,
            )
            .where(and_(*_still_an_alert_match(), *_eligible()))
        )
        async with self._sessions() as db:
            try:
                inserted = await _insert_items(db, pairs)
                await db.commit()
            except Exception:
                await db.rollback()
                raise
        return inserted

    # --- the run (steps 4 to 6) ---------------------------------------------------------

    async def run(self, day: date) -> RunOutcome:
        """Discover, send each candidate at most one Job_Alert for ``day``, record the run.

        A candidate with pending items from missed days gets them all in this one
        email (2.6). Repeating the run for the same day sends nothing more (5.3).
        """
        await self._start_run(day)
        discovered = await self.discover()
        accounts = await self._accounts_to_alert()
        sent = skipped = failed = 0
        limit = asyncio.Semaphore(self._concurrency)
        for start in range(0, len(accounts), BATCH_SIZE):
            batch = accounts[start : start + BATCH_SIZE]
            try:
                applied = await self._applied.applied_jobs(batch)
            except AppliedJobsUnavailableError:
                # Never risk alerting about a job already applied to (1.4): the batch
                # waits for the next run with its items still pending.
                logger.warning(
                    "job alerts for %d accounts skipped: applications unavailable", len(batch)
                )
                skipped += len(batch)
                continue
            await self._mark_applied(applied)
            results = await asyncio.gather(
                *(self._alert_one(account, day, limit) for account in batch)
            )
            sent += results.count("sent")
            skipped += results.count("skipped")
            failed += results.count("failed")
        await self._finish_run(day, sent=sent, skipped=skipped, failed=failed)
        logger.info(
            "job alert run %s: %d discovered, %d sent, %d skipped, %d failed",
            day.isoformat(),
            discovered,
            sent,
            skipped,
            failed,
        )
        return RunOutcome(discovered=discovered, sent=sent, skipped=skipped, failed=failed)

    async def _start_run(self, day: date) -> None:
        async with self._sessions() as db:
            await db.execute(
                insert(JobAlertRun)
                .values(business_date=day, started_at=self._clock())
                .on_conflict_do_nothing(index_elements=[JobAlertRun.business_date])
            )
            await db.commit()

    async def _finish_run(self, day: date, *, sent: int, skipped: int, failed: int) -> None:
        # Added, not replaced: a run repeated after a crash adds what it did itself.
        async with self._sessions() as db:
            await db.execute(
                update(JobAlertRun)
                .where(JobAlertRun.business_date == day)
                .values(
                    finished_at=self._clock(),
                    sent=JobAlertRun.sent + sent,
                    skipped=JobAlertRun.skipped + skipped,
                    failed=JobAlertRun.failed + failed,
                )
            )
            await db.commit()

    async def _accounts_to_alert(self) -> list[str]:
        """Eligible candidates, alerts not off, with at least one pending item (1.6, 4.3)."""
        query = (
            select(JobAlertItem.account_identifier)
            .join(
                CandidateSnapshot,
                CandidateSnapshot.account_identifier == JobAlertItem.account_identifier,
            )
            .outerjoin(
                JobAlertSetting,
                JobAlertSetting.account_identifier == JobAlertItem.account_identifier,
            )
            .where(
                JobAlertItem.state == "pending",
                func.coalesce(JobAlertSetting.enabled, True).is_(True),
                *_eligible(),
            )
            .distinct()
            .order_by(JobAlertItem.account_identifier)
        )
        async with self._sessions() as db:
            return list((await db.scalars(query)).all())

    async def _mark_applied(self, applied: dict[str, set[str]]) -> None:
        """Pending items for jobs the candidate has an application on become ``applied`` (1.4)."""
        async with self._sessions() as db:
            for account, job_ids in applied.items():
                if not job_ids:
                    continue
                await db.execute(
                    update(JobAlertItem)
                    .where(
                        JobAlertItem.account_identifier == account,
                        JobAlertItem.job_id.in_(job_ids),
                        JobAlertItem.state == "pending",
                    )
                    .values(state="applied")
                )
            await db.commit()

    async def _alert_one(self, account: str, day: date, limit: asyncio.Semaphore) -> str:
        """One candidate's Job_Alert: ``sent``, ``failed``, ``skipped`` or ``none``."""
        async with limit:
            alert_id = await self._claim(account, day)
            if alert_id is None:
                return "none"  # already handled today (5.3)
            jobs = await self._jobs(account)
            if not jobs:
                await self._release(alert_id)
                return "none"  # nothing left to send: no email (2.3)
            try:
                contact = await self._contacts.get_contact(account)
            except IdentityUnavailableError:
                logger.warning("job alert for account %s skipped: contact unavailable", account)
                await self._release(alert_id)
                return "skipped"
            if contact is None:
                # Not Active or not verified: no email today, the items stay pending.
                await self._release(alert_id)
                return "skipped"
            listed, more = choose_jobs(jobs, self._max_jobs)
            sent = await self._sender.send(
                account_identifier=account,
                business_date=day,
                contact=contact,
                jobs=[job.alert_job for job in listed],
                more_count=more,
            )
            await self._record(alert_id, account, [job.job_id for job in listed], sent)
            return "sent" if sent else "failed"

    async def _claim(self, account: str, day: date) -> uuid.UUID | None:
        """The day's alert row for the account, or None when it already exists (2.1, 5.3)."""
        async with self._sessions() as db:
            claimed = await db.execute(
                insert(JobAlert)
                .values(
                    id=uuid.uuid4(),
                    account_identifier=account,
                    business_date=day,
                    state="preparing",
                    created_at=self._clock(),
                )
                .on_conflict_do_nothing(constraint="uq_job_alert_account_day")
                .returning(JobAlert.id)
            )
            alert_id: uuid.UUID | None = claimed.scalar_one_or_none()
            await db.commit()
            return alert_id

    async def _release(self, alert_id: uuid.UUID) -> None:
        async with self._sessions() as db:
            await db.execute(delete(JobAlert).where(JobAlert.id == alert_id))
            await db.commit()

    async def _jobs(self, account: str) -> list[_ScoredJob]:
        """The candidate's pending jobs still Alert_Matches; ``choose_jobs`` orders them."""
        query = (
            select(
                JobAlertItem.job_id,
                MatchResult.score,
                JobSnapshot.title,
                JobSnapshot.company_name,
                JobSnapshot.location,
                JobSnapshot.remote,
            )
            .join(
                CandidateSnapshot,
                CandidateSnapshot.account_identifier == JobAlertItem.account_identifier,
            )
            .join(
                MatchResult,
                and_(
                    MatchResult.record_id == CandidateSnapshot.record_id,
                    MatchResult.job_id == JobAlertItem.job_id,
                ),
            )
            .join(JobSnapshot, JobSnapshot.job_id == JobAlertItem.job_id)
            .where(
                JobAlertItem.account_identifier == account,
                JobAlertItem.state == "pending",
                *_still_an_alert_match(),
                *_eligible(),
            )
        )
        async with self._sessions() as db:
            rows = (await db.execute(query)).all()
        return [
            _ScoredJob(
                job_id=job_id,
                score=float(score),
                alert_job=AlertJob(
                    job_id=job_id,
                    title=title,
                    company_name=company,
                    location=location,
                    remote=remote,
                    band=Band.RECOMMENDED,
                ),
            )
            for job_id, score, title, company, location, remote in rows
        ]

    async def _record(
        self, alert_id: uuid.UUID, account: str, job_ids: list[str], sent: bool
    ) -> None:
        """Sent: the alert, its jobs and the time (5.1); failed: the jobs stay pending (5.2).

        Only the listed jobs are marked sent. Those beyond the limit were only
        counted in the email, so they stay pending for the next one (1.2, 2.5).
        """
        now = self._clock()
        async with self._sessions() as db:
            if sent:
                await db.execute(
                    update(JobAlert)
                    .where(JobAlert.id == alert_id)
                    .values(state="sent", sent_at=now, job_ids=job_ids)
                )
                await db.execute(
                    update(JobAlertItem)
                    .where(
                        JobAlertItem.account_identifier == account,
                        JobAlertItem.job_id.in_(job_ids),
                        JobAlertItem.state == "pending",
                    )
                    .values(state="sent", job_alert_id=alert_id)
                )
            else:
                await db.execute(
                    update(JobAlert)
                    .where(JobAlert.id == alert_id)
                    .values(state="failed", job_ids=job_ids)
                )
            await db.commit()


async def _release(lock: AsyncSession) -> None:
    """Release the run lock on the connection that holds it, or close that connection."""
    try:
        await lock.scalar(select(func.pg_advisory_unlock(RUN_LOCK_KEY)))
        await lock.commit()
    except Exception:
        # Closing the connection releases every lock it holds; never leave one behind.
        logger.exception("job alert run lock not released; closing its connection")
        connection = await lock.connection()
        await connection.invalidate()


async def _insert_items(db: AsyncSession, pairs: Select[str, str, str, datetime]) -> int:
    result = await db.execute(
        insert(JobAlertItem)
        .from_select(_ITEM_COLUMNS, pairs)
        .on_conflict_do_nothing(
            index_elements=[JobAlertItem.account_identifier, JobAlertItem.job_id]
        )
        .returning(JobAlertItem.job_id)
    )
    return len(result.all())
