"""Append-only candidate timeline.

``append`` is always called inside the transaction of the mutation it records, so
the entry and the state change commit together or not at all. There is no update
or delete method; the model rejects ORM updates and deletes as well. The single
sanctioned exception is ``scrub_for_erasure``, called only by the erasure
transaction (candidate-file-and-admin-notes 13.4).
"""

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.candidate_timeline import CandidateTimelineEntry
from app.models.enums import LifecycleState, ParseStatus, TimelineEventType

# Actor recorded in place of an erased Candidate's own Account_Identifier.
ERASED_ACTOR = "erased"

# Deletion status entries keep their detail through erasure: it holds no personal data.
_DELETION_EVENTS = (
    TimelineEventType.DELETION_REQUESTED,
    TimelineEventType.DELETION_CANCELLED,
    TimelineEventType.DELETION_ERASING,
    TimelineEventType.DELETION_COMPLETED,
    TimelineEventType.DELETION_COMPLETED_PENDING_DOWNSTREAM,
)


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

    async def scrub_for_erasure(self, *, record_id: uuid.UUID, candidate_actor_id: str) -> None:
        """Remove the free-text and personal content of a record's entries (13.4).

        Nulls ``detail`` on every non-deletion event and replaces the Candidate's own
        Account_Identifier as actor with ``erased``. A Core UPDATE: the ORM
        append-only guard stays in force everywhere else. Erasure only.
        """
        entry = CandidateTimelineEntry
        await self._db.execute(
            update(entry)
            .where(entry.record_id == record_id, entry.event_type.not_in(_DELETION_EVENTS))
            .values(detail=None)
        )
        await self._db.execute(
            update(entry)
            .where(entry.record_id == record_id, entry.actor_id == candidate_actor_id)
            .values(actor_id=ERASED_ACTOR)
        )
