"""The daily Alert_Run (job-alerts design "Run, step by step").

This module holds the steps that only touch ai-matching-service's own tables:
the one-time baseline (1.8) and the discover step (1.1 to 1.3, 1.6, 4.4). The
send step and the tick come in later tasks.

Both steps are single ``INSERT … SELECT … ON CONFLICT DO NOTHING`` statements on
``job_alert_item``, so an item that exists is never changed: a job sent once is
never sent again (1.2), and one suppressed while alerts were off stays so (4.4).
"""

from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import Select, and_, case, literal, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.jobs import OPEN_STATUS
from app.models.candidate_snapshot import CandidateSnapshot
from app.models.job_alert import BASELINE_DATE, JobAlertItem, JobAlertRun, JobAlertSetting
from app.models.job_snapshot import JobSnapshot
from app.models.match_result import MatchResult
from app.models.matching_enums import Band
from app.services.matching import APPROVED_ACTIVE

Clock = Callable[[], datetime]
_ITEM_COLUMNS = ["account_identifier", "job_id", "state", "discovered_at"]


class JobAlertRunService:
    def __init__(self, db: AsyncSession, *, clock: Clock = lambda: datetime.now(UTC)) -> None:
        self._db = db
        self._clock = clock

    async def baseline(self) -> int:
        """Mark every pair on a job open now as never to send; once only (1.8).

        Every stored Match on an Open job counts, in any band and stale or not: a
        pair that is Possible fit today and Recommended tomorrow is still a job that
        was open when alerts were switched on. Runs in one transaction with its
        ``job_alert_run`` row, which a second caller finds and skips. Returns the
        number of items suppressed (0 when the baseline had already run).
        """
        now = self._clock()
        try:
            claimed = await self._db.execute(
                insert(JobAlertRun)
                .values(business_date=BASELINE_DATE, started_at=now)
                .on_conflict_do_nothing(index_elements=[JobAlertRun.business_date])
                .returning(JobAlertRun.business_date)
            )
            if claimed.first() is None:
                await self._db.rollback()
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
            inserted = await self._insert_items(pairs)
            # The baseline sends nothing; its suppressed pairs are counted as skipped.
            await self._db.execute(
                update(JobAlertRun)
                .where(JobAlertRun.business_date == BASELINE_DATE)
                .values(finished_at=now, skipped=inserted)
            )
            await self._db.commit()
        except Exception:
            await self._db.rollback()
            raise
        return inserted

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
            .where(
                and_(
                    MatchResult.band == Band.RECOMMENDED,
                    MatchResult.stale.is_(False),
                    JobSnapshot.status == OPEN_STATUS,
                    CandidateSnapshot.lifecycle_state == APPROVED_ACTIVE,
                    CandidateSnapshot.eligible.is_(True),
                    CandidateSnapshot.facts_version_id.is_not(None),
                )
            )
        )
        try:
            inserted = await self._insert_items(pairs)
            await self._db.commit()
        except Exception:
            await self._db.rollback()
            raise
        return inserted

    async def _insert_items(self, pairs: Select[str, str, str, datetime]) -> int:
        result = await self._db.execute(
            insert(JobAlertItem)
            .from_select(_ITEM_COLUMNS, pairs)
            .on_conflict_do_nothing(
                index_elements=[JobAlertItem.account_identifier, JobAlertItem.job_id]
            )
            .returning(JobAlertItem.job_id)
        )
        return len(result.all())
