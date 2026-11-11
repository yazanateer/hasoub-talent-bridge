"""The AI_Notes_Contract (candidate-file-and-admin-notes, Requirement 7).

Service-to-service only, mounted under /internal; production ingress must not
route ``/internal/*`` publicly. Every route depends on ``require_internal_caller``
and never on a user role (7.4, 7.5). Notes are read on request; nothing is pushed.

This module is on the AI side of the import wall: it reaches only the AI-usable
table, through app/services/ai_notes.py, and must never import the human-only
note model or the admin notes service (6.2).
"""

import uuid
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_internal_caller
from app.db.session import get_session
from app.schemas.ai_notes import AiNote, AiNotesForRecord
from app.schemas.errors import ErrorResponse
from app.services.ai_notes import AiNotesService

router = APIRouter(dependencies=[Depends(require_internal_caller)])

_errors: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (401, 403, 404)
}


def get_ai_notes_service(db: AsyncSession = Depends(get_session)) -> AiNotesService:  # noqa: B008
    return AiNotesService(db)


@router.get("/candidates/{record_id}/ai-notes", response_model=AiNotesForRecord, responses=_errors)
async def ai_notes_for_record(
    record_id: uuid.UUID,
    notes: AiNotesService = Depends(get_ai_notes_service),  # noqa: B008
) -> AiNotesForRecord:
    # An erased or unknown record answers an empty set (7.8).
    return AiNotesForRecord(
        record_id=record_id, notes=await notes.list_for_record(record_id=record_id)
    )


@router.get("/ai-notes/{note_id}", response_model=AiNote, responses=_errors)
async def ai_note(
    note_id: uuid.UUID,
    notes: AiNotesService = Depends(get_ai_notes_service),  # noqa: B008
) -> AiNote:
    # A human-only id is indistinguishable from an unknown one (6.6).
    return await notes.get(note_id=note_id)
