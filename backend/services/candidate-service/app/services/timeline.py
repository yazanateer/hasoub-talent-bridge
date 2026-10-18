"""Append-only candidate timeline.

``append`` is always called inside the transaction of the mutation it records, so
the entry and the state change commit together or not at all. There is no update
or delete method; the model rejects ORM updates and deletes as well.
"""

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.candidate_timeline import CandidateTimelineEntry
from app.models.enums import LifecycleState, TimelineEventType


class TimelineService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def append(
        self,
        *,
        record_id: uuid.UUID,
        event_type: TimelineEventType,
        from_state: LifecycleState | None,
        to_state: LifecycleState | None,
        actor_id: str,
        at: datetime,
    ) -> CandidateTimelineEntry:
        # The caller holds the record's row lock (or has just inserted it), so the
        # next per-record seq cannot race; (record_id, seq) is unique regardless.
        last = await self._db.scalar(
            select(func.max(CandidateTimelineEntry.seq)).where(
                CandidateTimelineEntry.record_id == record_id
            )
        )
        entry = CandidateTimelineEntry(
            id=uuid.uuid4(),
            seq=(last or 0) + 1,
            record_id=record_id,
            event_type=event_type,
            from_state=from_state,
            to_state=to_state,
            actor_id=actor_id,
            created_at=at,
        )
        self._db.add(entry)
        await self._db.flush()
        return entry

    async def list_for_record(self, *, record_id: uuid.UUID) -> Sequence[CandidateTimelineEntry]:
        """All entries for the record, ascending by timestamp, ties broken by append order."""
        result = await self._db.scalars(
            select(CandidateTimelineEntry)
            .where(CandidateTimelineEntry.record_id == record_id)
            .order_by(CandidateTimelineEntry.created_at, CandidateTimelineEntry.seq)
        )
        return result.all()
