"""ShortlistService: the Recommendation_Action and its soft confirmation (Requirement 4).

An HL_Admin puts a candidate on a job's shortlist. The Band guides and never
decides: a candidate in any Band can be recommended (4.7). What the Band changes
is one question. Below Recommended, the first request is answered with the
candidate's score and Band and records nothing (4.4, 4.6); the same request with
the confirmation completes the action and writes an Override_Log entry with who
did it, for whom, for which job, at what score and Band, and when (4.5).

The shortlist entry and the override entry commit together or not at all. The
override is then reported to the candidate's timeline in candidate-service
(contract C6) with the override's id as the idempotency key. If that delivery
fails, the override is kept and a retry is scheduled; the action is not undone.

Nothing here changes a candidate's lifecycle state or any application.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.candidate import (
    CandidateServiceUnavailableError,
    TimelineEventOut,
    TimelineEventRejectedError,
)
from app.models.candidate_snapshot import CandidateSnapshot
from app.models.job_snapshot import JobSnapshot
from app.models.match_result import MatchResult
from app.models.matching_enums import Band, MatchTaskKind
from app.models.shortlist import JobShortlist, OverrideLog
from app.services.errors import BelowThresholdConfirmation, Forbidden, NotFound
from app.services.matching import TaskEnqueuer
from app.services.session import Session

logger = logging.getLogger(__name__)


class TimelineClient(Protocol):
    """The candidate-service client, as ShortlistService uses it."""

    async def post_timeline_event(self, event: TimelineEventOut) -> None: ...


@dataclass(frozen=True)
class ShortlistEntry:
    record_id: str
    job_id: str
    created_at: datetime
    # True when the entry was made below the Recommended band, after confirmation.
    override: bool = False


class ShortlistService:
    def __init__(
        self,
        db: AsyncSession,
        *,
        candidate: TimelineClient,
        tasks: TaskEnqueuer | None = None,
        clock: Any = lambda: datetime.now(UTC),
    ) -> None:
        self._db = db
        self._candidate = candidate
        self._tasks = tasks
        self._clock = clock

    @staticmethod
    def _require_admin(session: Session) -> None:
        if not session.is_admin:
            raise Forbidden()

    async def recommend(
        self, *, session: Session, job_id: str, record_id: str, confirm_below_threshold: bool
    ) -> ShortlistEntry:
        """Put the candidate on the job's shortlist.

        Raises ``BelowThresholdConfirmation`` with the score and Band, having
        written nothing, when the candidate's Band for the job is below
        Recommended and ``confirm_below_threshold`` is false. Recommending a
        candidate who is already on the shortlist returns the existing entry and
        writes nothing more.
        """
        self._require_admin(session)
        row = (
            await self._db.execute(
                select(MatchResult, CandidateSnapshot, JobSnapshot)
                .join(CandidateSnapshot, CandidateSnapshot.record_id == MatchResult.record_id)
                .join(JobSnapshot, JobSnapshot.job_id == MatchResult.job_id)
                .where(
                    MatchResult.job_id == job_id,
                    MatchResult.record_id == record_id,
                    CandidateSnapshot.eligible.is_(True),
                )
            )
        ).first()
        if row is None:
            # No score to weigh: an unknown pair, or a candidate who is not eligible.
            raise NotFound()
        result, _candidate, job = row

        existing = await self._entry(job_id, record_id)
        if existing is not None:
            return existing

        below = result.band is not Band.RECOMMENDED
        if below and not confirm_below_threshold:
            raise BelowThresholdConfirmation(score=result.score, band=result.band.value)

        now = self._clock()
        inserted = await self._db.execute(
            insert(JobShortlist)
            .values(
                id=uuid.uuid4(),
                job_id=job_id,
                record_id=record_id,
                actor_account_identifier=session.account_identifier,
                created_at=now,
            )
            .on_conflict_do_nothing(index_elements=[JobShortlist.job_id, JobShortlist.record_id])
            .returning(JobShortlist.id)
        )
        if inserted.first() is None:
            # Another request recommended the same candidate a moment earlier.
            await self._db.rollback()
            raced = await self._entry(job_id, record_id)
            assert raced is not None
            return raced

        override: OverrideLog | None = None
        if below:
            override = OverrideLog(
                id=uuid.uuid4(),
                job_id=job_id,
                record_id=record_id,
                actor_account_identifier=session.account_identifier,
                score=result.score,
                band=result.band,
                created_at=now,
            )
            self._db.add(override)
        event = self._event(override, job.title) if override is not None else None
        await self._db.commit()

        if event is not None:
            await self._deliver(event, record_id=record_id, job_id=job_id)
        return ShortlistEntry(
            record_id=record_id, job_id=job_id, created_at=now, override=override is not None
        )

    async def list_for_job(self, *, session: Session, job_id: str) -> list[ShortlistEntry]:
        """The job's shortlist, oldest first."""
        self._require_admin(session)
        if await self._db.get(JobSnapshot, job_id) is None:
            raise NotFound()
        rows = await self._db.execute(
            select(JobShortlist, OverrideLog.id)
            .join(
                OverrideLog,
                (OverrideLog.job_id == JobShortlist.job_id)
                & (OverrideLog.record_id == JobShortlist.record_id),
                isouter=True,
            )
            .where(JobShortlist.job_id == job_id)
            .order_by(JobShortlist.created_at, JobShortlist.record_id)
        )
        return [
            ShortlistEntry(
                record_id=entry.record_id,
                job_id=entry.job_id,
                created_at=entry.created_at,
                override=override_id is not None,
            )
            for entry, override_id in rows.all()
        ]

    async def redeliver_override(self, *, record_id: str, job_id: str) -> bool:
        """Send the pair's override event again; for the worker's ``timeline_retry``.

        True when the event was accepted, or when there is nothing to send or the
        owner refuses it for good. Raises ``CandidateServiceUnavailableError`` when
        the owner is still unreachable, so the worker counts the attempt.
        """
        override = await self._db.scalar(
            select(OverrideLog)
            .where(OverrideLog.record_id == record_id, OverrideLog.job_id == job_id)
            .order_by(OverrideLog.created_at.desc())
            .limit(1)
        )
        job = await self._db.get(JobSnapshot, job_id)
        if override is None:
            return True
        try:
            await self._candidate.post_timeline_event(
                self._event(override, job.title if job else "")
            )
        except TimelineEventRejectedError:
            logger.warning("override event %s was refused by candidate-service", override.id)
        return True

    # --- helpers ----------------------------------------------------------------

    async def _entry(self, job_id: str, record_id: str) -> ShortlistEntry | None:
        row = (
            await self._db.execute(
                select(JobShortlist, OverrideLog.id)
                .join(
                    OverrideLog,
                    (OverrideLog.job_id == JobShortlist.job_id)
                    & (OverrideLog.record_id == JobShortlist.record_id),
                    isouter=True,
                )
                .where(JobShortlist.job_id == job_id, JobShortlist.record_id == record_id)
            )
        ).first()
        if row is None:
            return None
        entry, override_id = row
        return ShortlistEntry(
            record_id=entry.record_id,
            job_id=entry.job_id,
            created_at=entry.created_at,
            override=override_id is not None,
        )

    @staticmethod
    def _event(override: OverrideLog, job_title: str) -> TimelineEventOut:
        return TimelineEventOut(
            record_id=override.record_id,
            actor_id=override.actor_account_identifier,
            idempotency_key=str(override.id),
            detail={
                "job_id": override.job_id,
                "job_title": job_title,
                "score": override.score,
                "band": override.band.value,
            },
        )

    async def _deliver(self, event: TimelineEventOut, *, record_id: str, job_id: str) -> None:
        """Report the override to the candidate's timeline; never undo the action."""
        try:
            await self._candidate.post_timeline_event(event)
        except CandidateServiceUnavailableError:
            logger.warning(
                "override event %s not delivered; a retry is scheduled", event.idempotency_key
            )
            if self._tasks is not None:
                await self._tasks.enqueue(
                    kind=MatchTaskKind.TIMELINE_RETRY, record_id=record_id, job_id=job_id
                )
        except TimelineEventRejectedError:
            # The owner will not take it (an erased record, for example): retrying
            # cannot help. The Override_Log entry here remains the record.
            logger.warning(
                "override event %s was refused by candidate-service", event.idempotency_key
            )
