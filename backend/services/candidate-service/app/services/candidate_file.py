"""The candidate file: the admin view and the Candidate self-view.

candidate-file-and-admin-notes, Requirements 1 to 4. Composes data this service
already owns (record, timeline, CV metadata and Confirmed_CV_Facts, notes,
deletion request); it holds nothing of its own and never calls
ai-matching-service (2.5). The admin view is read from one snapshot and recorded
as exactly one ``file`` view in the same transaction (1.8, 9.1); the self-view is
built only from Candidate-facing shapes and is never audited (4.1, 9.5).
"""

import uuid

from sqlalchemy import case, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.candidate_record import CandidateRecord
from app.models.candidate_thread import CandidateThread
from app.models.deletion_request import DeletionRequest
from app.models.enums import ViewType
from app.schemas.admin_note import AdminNoteOut
from app.schemas.candidate import CandidateRecordAdmin, CandidateRecordSelf
from app.schemas.candidate_file import (
    CandidateFileAdmin,
    CandidateFileCvAdmin,
    CandidateFileCvVersionAdmin,
    CandidateFileSelf,
    FileThreadSummaryAdmin,
    FileThreadSummarySelf,
)
from app.schemas.cv import document_admin, document_self
from app.schemas.deletion import DeletionRequestAdmin, DeletionRequestSelf
from app.schemas.timeline import TimelineEntryAdmin, TimelineEntrySelf
from app.services.admin_notes import AdminNoteService
from app.services.candidates import CandidateService
from app.services.cv import CvDocumentView, CvService
from app.services.deletion import OPEN_STATUSES
from app.services.errors import Forbidden, NotFound
from app.services.file_audit import FileViewAuditService
from app.services.object_storage import ObjectStore
from app.services.session import Role, Session
from app.services.timeline import TimelineService
from app.services.timeline_visibility import candidate_visible

SNAPSHOT_ISOLATION = "REPEATABLE READ"


class CandidateFileService:
    def __init__(
        self,
        db: AsyncSession,
        *,
        candidates: CandidateService,
        cv: CvService,
        notes: AdminNoteService,
        audit: FileViewAuditService,
        store: ObjectStore,
        isolation_level: str | None = SNAPSHOT_ISOLATION,
    ) -> None:
        self._db = db
        self._candidates = candidates
        self._cv = cv
        self._notes = notes
        self._audit = audit
        self._store = store
        # None only for tests whose session already runs inside an outer transaction.
        self._isolation_level = isolation_level
        self._timeline = TimelineService(db)

    async def _begin_snapshot(self) -> None:
        """Start the read transaction at REPEATABLE READ, so every section is one snapshot."""
        if self._isolation_level is None:
            return
        assert not self._db.in_transaction(), "the file must be read in a fresh transaction"
        await self._db.connection(execution_options={"isolation_level": self._isolation_level})

    async def _file_available(self, ref: str) -> bool:
        # A missing object or a storage error never fails the file (2.7).
        try:
            return await self._store.exists(ref=ref)
        except Exception:
            return False

    async def _cv_admin(self, view: CvDocumentView | None) -> CandidateFileCvAdmin:
        if view is None:
            return CandidateFileCvAdmin(
                current_version_id=None,
                current_facts=None,
                current_facts_version_id=None,
                versions=[],
            )
        document = document_admin(view)
        refs = {version.id: version.storage_ref for version in view.versions}
        versions = [
            CandidateFileCvVersionAdmin(
                **version.model_dump(), file_available=await self._file_available(refs[version.id])
            )
            for version in document.versions
        ]
        return CandidateFileCvAdmin(
            current_version_id=document.current_version_id,
            current_facts=document.current_facts,
            current_facts_version_id=document.current_facts_version_id,
            versions=versions,
        )

    async def _latest_deletion(self, record: CandidateRecord) -> DeletionRequest | None:
        """The open request if there is one, else the most recent."""
        is_open = case((DeletionRequest.status.in_(OPEN_STATUSES), 1), else_=0)
        return await self._db.scalar(
            select(DeletionRequest)
            .where(DeletionRequest.record_id == record.id)
            .order_by(is_open.desc(), DeletionRequest.requested_at.desc())
            .limit(1)
        )

    async def _threads(self, record: CandidateRecord) -> list[CandidateThread]:
        """The record's Candidate_Threads, ordered as threads Requirement 3.1 defines."""
        rows = await self._db.scalars(
            select(CandidateThread)
            .where(CandidateThread.candidate_record_id == record.id)
            .order_by(CandidateThread.last_message_at.desc(), CandidateThread.id)
        )
        return list(rows.all())

    async def get_admin_file(self, *, session: Session, record_id: uuid.UUID) -> CandidateFileAdmin:
        if not session.is_admin:
            raise Forbidden()
        await self._begin_snapshot()
        try:
            record = await self._candidates.load_record_admin(session=session, record_id=record_id)
        except NotFound:
            await self._db.rollback()
            raise
        timeline = await self._timeline.list_for_record(record_id=record.id)
        cv = await self._cv_admin(await self._cv.view_for_record(record))
        notes = await self._notes.list_unaudited(record_id=record.id)
        deletion = await self._latest_deletion(record)
        threads = await self._threads(record)
        result = CandidateFileAdmin(
            record=CandidateRecordAdmin.model_validate(record),
            cv=cv,
            notes=[AdminNoteOut.model_validate(note) for note in notes],
            timeline=[TimelineEntryAdmin.model_validate(entry) for entry in timeline],
            deletion_request=(
                DeletionRequestAdmin.model_validate(deletion) if deletion is not None else None
            ),
            threads=[FileThreadSummaryAdmin.model_validate(t) for t in threads],
        )
        await self._audit.record(
            admin_id=session.account_identifier, record_id=record.id, view_type=ViewType.FILE
        )
        await self._audit.commit()
        return result

    async def get_self_file(self, *, session: Session) -> CandidateFileSelf:
        """The caller's own file, derived from the session alone (3.2); never audited (9.5)."""
        if session.role is not Role.CANDIDATE:
            raise Forbidden()
        record = await self._db.scalar(
            select(CandidateRecord).where(
                CandidateRecord.account_identifier == session.account_identifier,
                CandidateRecord.is_current.is_(True),
                CandidateRecord.erased_at.is_(None),
            )
        )
        if record is None:
            raise NotFound("No candidate record exists for this account.")
        view = await self._cv.view_for_record(record)
        entries = await self._timeline.list_for_record(record_id=record.id)
        deletion = await self._latest_deletion(record)
        open_deletion = (
            deletion if deletion is not None and deletion.status in OPEN_STATUSES else None
        )
        return CandidateFileSelf(
            profile=CandidateRecordSelf.model_validate(record),
            cv=document_self(view) if view is not None else None,
            timeline=[TimelineEntrySelf.model_validate(e) for e in candidate_visible(entries)],
            deletion_request=(
                DeletionRequestSelf.model_validate(open_deletion) if open_deletion else None
            ),
            threads=[FileThreadSummarySelf.model_validate(t) for t in await self._threads(record)],
        )
