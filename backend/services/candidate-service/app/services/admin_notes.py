"""Two-tier admin notes (candidate-file-and-admin-notes, Requirements 5, 6 and 8).

HL_Admin only: every method re-checks the role, independently of the router (5.14).
Each mutation commits together with exactly one timeline entry that carries the
note id and tier, never the body; if the entry cannot be written nothing changes
(8.1, 8.2, 8.5).

This is the only module, besides erasure, that touches ``HumanOnlyNote``. Nothing
here calls an outbound client, and no note body is ever logged (6.4, 6.7).
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock, utcnow
from app.models.ai_usable_note import AiUsableNote
from app.models.candidate_record import CandidateRecord
from app.models.enums import NoteTier, TimelineEventType, ViewType
from app.models.human_only_note import HumanOnlyNote
from app.services.errors import Forbidden, NotFound, ValidationFailed
from app.services.file_audit import FileViewAuditService
from app.services.session import Session
from app.services.timeline import TimelineService

NOTE_BODY_MAX_LENGTH = 5000

_TABLE_FOR_TIER: dict[NoteTier, type[AiUsableNote] | type[HumanOnlyNote]] = {
    NoteTier.AI_USABLE: AiUsableNote,
    NoteTier.HUMAN_ONLY: HumanOnlyNote,
}


@dataclass(frozen=True)
class AdminNote:
    """A note of either tier; the tier is the table the note lives in."""

    id: uuid.UUID
    record_id: uuid.UUID
    tier: NoteTier
    body: str
    author_identifier: str
    created_at: datetime
    updated_at: datetime
    note_seq: int


def _view(row: AiUsableNote | HumanOnlyNote) -> AdminNote:
    tier = NoteTier.AI_USABLE if isinstance(row, AiUsableNote) else NoteTier.HUMAN_ONLY
    return AdminNote(
        id=row.id,
        record_id=row.record_id,
        tier=tier,
        body=row.body,
        author_identifier=row.author_identifier,
        created_at=row.created_at,
        updated_at=row.updated_at,
        note_seq=row.note_seq,
    )


def parse_tier(tier: object) -> NoteTier:
    """The tier, or a validation error naming ``tier`` (5.2, 5.3)."""
    try:
        if not isinstance(tier, str):
            raise ValueError(tier)
        return NoteTier(tier)
    except ValueError:
        raise ValidationFailed(
            "The note tier must be AI_Usable or Human_Only.", field="tier"
        ) from None


def validate_note_body(body: str) -> str:
    """The trimmed body, or a validation error naming ``body`` (5.4)."""
    trimmed = body.strip()
    if not 1 <= len(trimmed) <= NOTE_BODY_MAX_LENGTH:
        raise ValidationFailed(
            f"The note must be 1 to {NOTE_BODY_MAX_LENGTH} characters.", field="body"
        )
    return trimmed


def _require_admin(session: Session) -> None:
    if not session.is_admin:
        raise Forbidden()


class AdminNoteService:
    def __init__(
        self, db: AsyncSession, audit: FileViewAuditService, clock: Clock = utcnow
    ) -> None:
        self._db = db
        self._audit = audit
        self._clock = clock
        self._timeline = TimelineService(db)

    async def _live_record(self, record_id: uuid.UUID, *, lock: bool = False) -> CandidateRecord:
        query = select(CandidateRecord).where(
            CandidateRecord.id == record_id, CandidateRecord.erased_at.is_(None)
        )
        if lock:
            query = query.with_for_update().execution_options(populate_existing=True)
        record = await self._db.scalar(query)
        if record is None:
            if lock:
                await self._db.rollback()
            raise NotFound()
        return record

    async def _locked_note(
        self, record_id: uuid.UUID, note_id: uuid.UUID
    ) -> AiUsableNote | HumanOnlyNote:
        """The note under a row lock; 404 unless it exists on this record (5.5)."""
        row: AiUsableNote | HumanOnlyNote | None = await self._db.scalar(
            select(AiUsableNote)
            .where(AiUsableNote.id == note_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if row is None:
            row = await self._db.scalar(
                select(HumanOnlyNote)
                .where(HumanOnlyNote.id == note_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        if row is None or row.record_id != record_id:
            await self._db.rollback()
            raise NotFound()
        return row

    async def _append(
        self,
        *,
        event: TimelineEventType,
        record_id: uuid.UUID,
        note_id: uuid.UUID,
        tier: NoteTier,
        session: Session,
        at: datetime,
    ) -> None:
        await self._timeline.append(
            record_id=record_id,
            event_type=event,
            from_state=None,
            to_state=None,
            actor_id=session.account_identifier,
            at=at,
            detail={"note_id": str(note_id), "note_tier": tier.value},
        )

    async def create(
        self, *, session: Session, record_id: uuid.UUID, tier: object, body: str
    ) -> AdminNote:
        _require_admin(session)
        note_tier = parse_tier(tier)
        text = validate_note_body(body)
        record = await self._live_record(record_id, lock=True)
        now = self._clock()
        model = _TABLE_FOR_TIER[note_tier]
        row = model(
            id=uuid.uuid4(),
            record_id=record.id,
            author_identifier=session.account_identifier,
            body=text,
            created_at=now,
            updated_at=now,
        )
        try:
            self._db.add(row)
            await self._db.flush()
            await self._append(
                event=TimelineEventType.NOTE_CREATED,
                record_id=record.id,
                note_id=row.id,
                tier=note_tier,
                session=session,
                at=now,
            )
            await self._db.commit()
        except Exception:
            await self._db.rollback()
            raise
        return _view(row)

    async def list_unaudited(self, *, record_id: uuid.UUID) -> list[AdminNote]:
        """Both tiers, oldest first; ties broken by the shared creation sequence (5.6)."""
        rows: list[AiUsableNote | HumanOnlyNote] = [
            *(
                await self._db.scalars(
                    select(AiUsableNote).where(AiUsableNote.record_id == record_id)
                )
            ),
            *(
                await self._db.scalars(
                    select(HumanOnlyNote).where(HumanOnlyNote.record_id == record_id)
                )
            ),
        ]
        notes = [_view(row) for row in rows]
        return sorted(notes, key=lambda n: (n.created_at, n.note_seq))

    async def list_for_record(self, *, session: Session, record_id: uuid.UUID) -> list[AdminNote]:
        """Every note of the record, recorded as a ``notes`` view (9.2)."""
        _require_admin(session)
        await self._live_record(record_id)
        notes = await self.list_unaudited(record_id=record_id)
        await self._audit.record(
            admin_id=session.account_identifier, record_id=record_id, view_type=ViewType.NOTES
        )
        await self._audit.commit()
        return notes

    async def edit(
        self,
        *,
        session: Session,
        record_id: uuid.UUID,
        note_id: uuid.UUID,
        body: str,
        tier: object | None = None,
    ) -> AdminNote:
        """Replace the body; only the author may, and the tier never changes (5.7 to 5.10)."""
        _require_admin(session)
        await self._live_record(record_id, lock=True)
        row = await self._locked_note(record_id, note_id)
        stored = _view(row).tier
        try:
            if row.author_identifier != session.account_identifier:
                raise Forbidden("Only the author can edit this note.")
            if tier is not None and parse_tier(tier) is not stored:
                raise ValidationFailed("The tier of a note cannot be changed.", field="tier")
            text = validate_note_body(body)
            now = self._clock()
            row.body = text
            row.updated_at = now
            await self._db.flush()
            await self._append(
                event=TimelineEventType.NOTE_EDITED,
                record_id=record_id,
                note_id=row.id,
                tier=stored,
                session=session,
                at=now,
            )
            await self._db.commit()
        except Exception:
            await self._db.rollback()
            raise
        return _view(row)

    async def delete(self, *, session: Session, record_id: uuid.UUID, note_id: uuid.UUID) -> None:
        """Remove the note row, so its body is gone from every store (5.11, 7.7)."""
        _require_admin(session)
        await self._live_record(record_id, lock=True)
        row = await self._locked_note(record_id, note_id)
        stored = _view(row).tier
        try:
            if row.author_identifier != session.account_identifier:
                raise Forbidden("Only the author can delete this note.")
            await self._db.delete(row)
            await self._db.flush()
            await self._append(
                event=TimelineEventType.NOTE_DELETED,
                record_id=record_id,
                note_id=note_id,
                tier=stored,
                session=session,
                at=self._clock(),
            )
            await self._db.commit()
        except Exception:
            await self._db.rollback()
            raise
