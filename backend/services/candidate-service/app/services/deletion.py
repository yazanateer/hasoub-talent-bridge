"""Candidate deletion requests (candidate-file-and-admin-notes, Requirement 12).

``DELETION_TRANSITIONS`` is the Deletion_Status table as data, like the lifecycle
table: every status change applied anywhere must be one of these pairs and is
committed together with exactly one timeline entry (8.3). A Candidate requests
and cancels; erasure (app/services/erasure.py) fulfils.

Lock order is always the request row, then the record row, so a concurrent cancel
and fulfil serialize instead of deadlocking.
"""

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock, utcnow
from app.models.candidate_record import CandidateRecord
from app.models.deletion_request import DeletionRequest
from app.models.enums import DeletionStatus, TimelineEventType
from app.models.erasure_tombstone import ErasureTombstone
from app.services.errors import DeletionAlreadyOpen, DeletionNotCancellable, Forbidden, NotFound
from app.services.session import Role, Session
from app.services.timeline import TimelineService

_D = DeletionStatus

DELETION_TRANSITIONS: frozenset[tuple[DeletionStatus, DeletionStatus]] = frozenset(
    {
        (_D.REQUESTED, _D.CANCELLED),
        (_D.REQUESTED, _D.ERASING),
        (_D.ERASING, _D.COMPLETED),
        (_D.ERASING, _D.COMPLETED_PENDING_DOWNSTREAM),
        (_D.COMPLETED_PENDING_DOWNSTREAM, _D.COMPLETED),
    }
)

# A request in one of these counts as open: no second request may be created (12.2).
OPEN_STATUSES: frozenset[DeletionStatus] = frozenset(
    {_D.REQUESTED, _D.ERASING, _D.COMPLETED_PENDING_DOWNSTREAM}
)

EVENT_FOR_STATUS: dict[DeletionStatus, TimelineEventType] = {
    _D.REQUESTED: TimelineEventType.DELETION_REQUESTED,
    _D.CANCELLED: TimelineEventType.DELETION_CANCELLED,
    _D.ERASING: TimelineEventType.DELETION_ERASING,
    _D.COMPLETED: TimelineEventType.DELETION_COMPLETED,
    _D.COMPLETED_PENDING_DOWNSTREAM: TimelineEventType.DELETION_COMPLETED_PENDING_DOWNSTREAM,
}


async def append_status_entry(
    timeline: TimelineService,
    request: DeletionRequest,
    *,
    actor_id: str,
    at: datetime,
) -> None:
    """The one timeline entry for a status change; carries no personal data (13.12)."""
    await timeline.append(
        record_id=request.record_id,
        event_type=EVENT_FOR_STATUS[request.status],
        from_state=None,
        to_state=None,
        actor_id=actor_id,
        at=at,
        detail={"deletion_request_id": str(request.id), "deletion_status": request.status.value},
    )


def apply_transition(request: DeletionRequest, target: DeletionStatus, at: datetime) -> None:
    """Move the request to ``target``; only pairs in DELETION_TRANSITIONS are permitted."""
    if (request.status, target) not in DELETION_TRANSITIONS:
        raise AssertionError(f"deletion transition {request.status} -> {target} not permitted")
    request.status = target
    request.updated_at = at


class DeletionService:
    def __init__(self, db: AsyncSession, clock: Clock = utcnow) -> None:
        self._db = db
        self._clock = clock
        self._timeline = TimelineService(db)

    async def _own_record_id(self, session: Session) -> uuid.UUID:
        """The caller's live record, derived from the session alone (12.7)."""
        if session.role is not Role.CANDIDATE:
            raise Forbidden()
        record_id = await self._db.scalar(
            select(CandidateRecord.id).where(
                CandidateRecord.account_identifier == session.account_identifier,
                CandidateRecord.is_current.is_(True),
                CandidateRecord.erased_at.is_(None),
            )
        )
        if record_id is None:
            raise NotFound("No candidate record exists for this account.")
        return record_id

    async def _lock_record(self, record_id: uuid.UUID) -> None:
        await self._db.execute(
            select(CandidateRecord.id).where(CandidateRecord.id == record_id).with_for_update()
        )

    async def request(self, *, session: Session) -> DeletionRequest:
        """Open a request in any lifecycle state, leaving the state untouched (12.1, 12.10)."""
        record_id = await self._own_record_id(session)
        await self._lock_record(record_id)
        open_request = await self._db.scalar(
            select(DeletionRequest.id).where(
                DeletionRequest.record_id == record_id, DeletionRequest.status.in_(OPEN_STATUSES)
            )
        )
        if open_request is not None:
            await self._db.rollback()
            raise DeletionAlreadyOpen()
        now = self._clock()
        request = DeletionRequest(
            id=uuid.uuid4(),
            record_id=record_id,
            status=DeletionStatus.REQUESTED,
            requested_at=now,
            updated_at=now,
        )
        try:
            self._db.add(request)
            await self._db.flush()
        except IntegrityError as exc:  # a concurrent request won the partial unique index
            await self._db.rollback()
            raise DeletionAlreadyOpen() from exc
        try:
            await append_status_entry(
                self._timeline, request, actor_id=session.account_identifier, at=now
            )
            await self._db.commit()
        except Exception:
            await self._db.rollback()
            raise
        return request

    async def cancel(self, *, session: Session) -> DeletionRequest:
        """Requested -> Cancelled; any other status is a conflict naming it (12.4, 12.5)."""
        record_id = await self._own_record_id(session)
        request = await self._db.scalar(
            select(DeletionRequest)
            .where(DeletionRequest.record_id == record_id)
            .order_by(DeletionRequest.requested_at.desc())
            .limit(1)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if request is None:
            await self._db.rollback()
            raise NotFound("There is no deletion request to cancel.")
        if request.status is not DeletionStatus.REQUESTED:
            current = request.status
            await self._db.rollback()
            raise DeletionNotCancellable(current)
        await self._lock_record(record_id)
        now = self._clock()
        try:
            apply_transition(request, DeletionStatus.CANCELLED, now)
            await self._db.flush()
            await append_status_entry(
                self._timeline, request, actor_id=session.account_identifier, at=now
            )
            await self._db.commit()
        except Exception:
            await self._db.rollback()
            raise
        return request

    async def list(
        self, *, session: Session, status: DeletionStatus | None = None
    ) -> Sequence[DeletionRequest]:
        """Every request, newest first, optionally filtered by status (12.8). HL_Admin only."""
        if not session.is_admin:
            raise Forbidden()
        query = select(DeletionRequest).order_by(
            DeletionRequest.requested_at.desc(), DeletionRequest.id
        )
        if status is not None:
            query = query.where(DeletionRequest.status == status)
        return (await self._db.scalars(query)).all()

    async def tombstone(self, *, session: Session, record_id: uuid.UUID) -> ErasureTombstone:
        """What remains of an erased record, for an HL_Admin only (14.6, 14.7)."""
        if not session.is_admin:
            raise Forbidden()
        tombstone = await self._db.get(ErasureTombstone, record_id)
        if tombstone is None:
            raise NotFound()
        return tombstone
