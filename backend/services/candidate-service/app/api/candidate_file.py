"""HL_Admin candidate file: the file, notes, audit log and erasure tombstone.

candidate-file-and-admin-notes, Requirements 1, 5, 9, 10 and 14. Every handler
depends on the HL_Admin role check; each service re-checks the role (11.1). A
Candidate gets 403 here before any lookup, whatever the id (3.5, 4.9). The audit
log has no PUT, PATCH or DELETE route, so FastAPI answers 405 (9.9).
"""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_candidate_service,
    get_clock,
    get_cv_service,
    get_object_store,
    require_role,
)
from app.core.clock import Clock
from app.core.config import Settings, get_settings
from app.db.session import get_session
from app.schemas.admin_note import AdminNoteOut, NoteCreateIn, NoteEditIn
from app.schemas.candidate_file import CandidateFileAdmin
from app.schemas.deletion import ErasureTombstoneOut
from app.schemas.errors import ErrorResponse
from app.schemas.file_audit import AuditEntryOut, AuditLogPage
from app.services.admin_notes import AdminNoteService
from app.services.candidate_file import SNAPSHOT_ISOLATION, CandidateFileService
from app.services.candidates import CandidateService
from app.services.cv import CvService
from app.services.deletion import DeletionService
from app.services.file_audit import FileViewAuditService
from app.services.object_storage import ObjectStore
from app.services.session import Role, Session

router = APIRouter()

_errors: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (401, 403, 404, 422, 503)
}

admin_only = require_role(Role.HL_ADMIN)


def get_file_audit_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
    clock: Clock = Depends(get_clock),  # noqa: B008
) -> FileViewAuditService:
    return FileViewAuditService(db, settings, clock)


def get_admin_note_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    audit: FileViewAuditService = Depends(get_file_audit_service),  # noqa: B008
    clock: Clock = Depends(get_clock),  # noqa: B008
) -> AdminNoteService:
    return AdminNoteService(db, audit, clock)


def get_snapshot_isolation() -> str | None:
    """The file is read at REPEATABLE READ (1.8); tests on a savepoint session override it."""
    return SNAPSHOT_ISOLATION


def get_candidate_file_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    candidates: CandidateService = Depends(get_candidate_service),  # noqa: B008
    cv: CvService = Depends(get_cv_service),  # noqa: B008
    notes: AdminNoteService = Depends(get_admin_note_service),  # noqa: B008
    audit: FileViewAuditService = Depends(get_file_audit_service),  # noqa: B008
    store: ObjectStore = Depends(get_object_store),  # noqa: B008
    isolation_level: str | None = Depends(get_snapshot_isolation),  # noqa: B008
) -> CandidateFileService:
    return CandidateFileService(
        db,
        candidates=candidates,
        cv=cv,
        notes=notes,
        audit=audit,
        store=store,
        isolation_level=isolation_level,
    )


def get_deletion_service(
    db: AsyncSession = Depends(get_session),  # noqa: B008
    clock: Clock = Depends(get_clock),  # noqa: B008
) -> DeletionService:
    return DeletionService(db, clock)


@router.get("/candidates/{record_id}/file", response_model=CandidateFileAdmin, responses=_errors)
async def admin_file(
    record_id: uuid.UUID,
    session: Session = Depends(admin_only),  # noqa: B008
    files: CandidateFileService = Depends(get_candidate_file_service),  # noqa: B008
) -> CandidateFileAdmin:
    return await files.get_admin_file(session=session, record_id=record_id)


@router.get("/candidates/{record_id}/notes", response_model=list[AdminNoteOut], responses=_errors)
async def list_notes(
    record_id: uuid.UUID,
    session: Session = Depends(admin_only),  # noqa: B008
    notes: AdminNoteService = Depends(get_admin_note_service),  # noqa: B008
) -> list[AdminNoteOut]:
    found = await notes.list_for_record(session=session, record_id=record_id)
    return [AdminNoteOut.model_validate(note) for note in found]


@router.post(
    "/candidates/{record_id}/notes",
    status_code=status.HTTP_201_CREATED,
    response_model=AdminNoteOut,
    responses=_errors,
)
async def create_note(
    record_id: uuid.UUID,
    body: NoteCreateIn,
    session: Session = Depends(admin_only),  # noqa: B008
    notes: AdminNoteService = Depends(get_admin_note_service),  # noqa: B008
) -> AdminNoteOut:
    note = await notes.create(session=session, record_id=record_id, tier=body.tier, body=body.body)
    return AdminNoteOut.model_validate(note)


@router.put(
    "/candidates/{record_id}/notes/{note_id}", response_model=AdminNoteOut, responses=_errors
)
async def edit_note(
    record_id: uuid.UUID,
    note_id: uuid.UUID,
    body: NoteEditIn,
    session: Session = Depends(admin_only),  # noqa: B008
    notes: AdminNoteService = Depends(get_admin_note_service),  # noqa: B008
) -> AdminNoteOut:
    note = await notes.edit(
        session=session, record_id=record_id, note_id=note_id, body=body.body, tier=body.tier
    )
    return AdminNoteOut.model_validate(note)


@router.delete(
    "/candidates/{record_id}/notes/{note_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=_errors,
)
async def delete_note(
    record_id: uuid.UUID,
    note_id: uuid.UUID,
    session: Session = Depends(admin_only),  # noqa: B008
    notes: AdminNoteService = Depends(get_admin_note_service),  # noqa: B008
) -> Response:
    await notes.delete(session=session, record_id=record_id, note_id=note_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/candidates/{record_id}/audit-log", response_model=AuditLogPage, responses=_errors)
async def audit_log(
    record_id: uuid.UUID,
    limit: int | None = None,
    cursor: str | None = None,
    session: Session = Depends(admin_only),  # noqa: B008
    audit: FileViewAuditService = Depends(get_file_audit_service),  # noqa: B008
) -> AuditLogPage:
    # Reading the log is not itself audited (10.4).
    page = await audit.page(session=session, record_id=record_id, limit=limit, cursor=cursor)
    return AuditLogPage(
        entries=[AuditEntryOut.model_validate(entry) for entry in page.entries],
        next_cursor=page.next_cursor,
    )


@router.get(
    "/candidates/{record_id}/erasure-tombstone",
    response_model=ErasureTombstoneOut,
    responses=_errors,
)
async def erasure_tombstone(
    record_id: uuid.UUID,
    session: Session = Depends(admin_only),  # noqa: B008
    deletions: DeletionService = Depends(get_deletion_service),  # noqa: B008
) -> ErasureTombstoneOut:
    tombstone = await deletions.tombstone(session=session, record_id=record_id)
    return ErasureTombstoneOut.model_validate(tombstone)
