"""Append-only candidate timeline.

``append`` is always called inside the transaction of the mutation it records, so
the entry and the state change commit together or not at all. There is no update
or delete method; the model rejects ORM updates and deletes as well.
"""

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.candidate_timeline import CandidateTimelineEntry
from app.models.enums import LifecycleState, ParseStatus, TimelineEventType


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
        from_parse_status: ParseStatus | None = None,
        to_parse_status: ParseStatus | None = None,
        detail: dict[str, Any] | None = None,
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
            from_parse_status=from_parse_status,
            to_parse_status=to_parse_status,
            detail=detail,
            actor_id=actor_id,
            created_at=at,
        )
        self._db.add(entry)
        await self._db.flush()
        return entry

    async def append_cv_event(
        self,
        *,
        record_id: uuid.UUID,
        event_type: TimelineEventType,
        from_parse_status: ParseStatus | None,
        to_parse_status: ParseStatus,
        actor_id: str,
        at: datetime,
        detail: dict[str, Any] | None = None,
    ) -> CandidateTimelineEntry:
        """Append one CV event (cv-upload-and-parsing 6.4, 8.6, 9.6).

        The parse-status columns carry the transition; the lifecycle columns stay
        null so CV events never corrupt the lifecycle history.
        """
        return await self.append(
            record_id=record_id,
            event_type=event_type,
            from_state=None,
            to_state=None,
            actor_id=actor_id,
            at=at,
            from_parse_status=from_parse_status,
            to_parse_status=to_parse_status,
            detail=detail,
        )

    async def list_for_record(self, *, record_id: uuid.UUID) -> Sequence[CandidateTimelineEntry]:
        """All entries for the record, ascending by timestamp, ties broken by append order."""
        result = await self._db.scalars(
            select(CandidateTimelineEntry)
            .where(CandidateTimelineEntry.record_id == record_id)
            .order_by(CandidateTimelineEntry.created_at, CandidateTimelineEntry.seq)
        )
        return result.all()
