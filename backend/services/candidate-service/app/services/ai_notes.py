"""The AI_Notes_Contract service (candidate-file-and-admin-notes, Requirement 7).

Reads the AI-usable note table and nothing else: the human-only table is not
imported here, so no query used to serve the contract can return a human-only
note (6.3). Notes are exposed on request only; nothing is ever pushed (7.9).
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ai_usable_note import AiUsableNote
from app.models.candidate_record import CandidateRecord
from app.schemas.ai_notes import AiNote
from app.services.errors import NotFound


def _note(row: AiUsableNote) -> AiNote:
    return AiNote(
        note_id=row.id, body=row.body, created_at=row.created_at, updated_at=row.updated_at
    )


class AiNotesService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def list_for_record(self, *, record_id: uuid.UUID) -> list[AiNote]:
        """The record's AI-usable notes, oldest first; empty for an erased or unknown record."""
        rows = await self._db.scalars(
            select(AiUsableNote)
            .join(CandidateRecord, CandidateRecord.id == AiUsableNote.record_id)
            .where(AiUsableNote.record_id == record_id, CandidateRecord.erased_at.is_(None))
            .order_by(AiUsableNote.created_at, AiUsableNote.note_seq)
        )
        return [_note(row) for row in rows]

    async def get(self, *, note_id: uuid.UUID) -> AiNote:
        """One AI-usable note; any other id, human-only ones included, is not-found (6.6)."""
        row = await self._db.scalar(
            select(AiUsableNote)
            .join(CandidateRecord, CandidateRecord.id == AiUsableNote.record_id)
            .where(AiUsableNote.id == note_id, CandidateRecord.erased_at.is_(None))
        )
        if row is None:
            raise NotFound()
        return _note(row)
