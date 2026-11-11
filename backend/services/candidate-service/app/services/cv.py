"""CV upload, parse status, review, confirmation and versioning business rules.

candidate-service is the source of truth for CV metadata and the Confirmed_CV_Facts
(cv-upload-and-parsing, Requirement 3). Parsing artifacts stay in
ai-matching-service and are reached only through app/clients/ai_matching.py; the
Original_File is reached only through the Object_Storage_Interface.

Every Parse_Status change goes through the ParseStatusMachine and commits together
with exactly one timeline entry; a rejected change mutates nothing. Roles are
re-checked here independently of the routers' require_role dependency, and every
read applies the row-level ownership rule (Requirement 10).
"""

import hashlib
import hmac
import io
import logging
import uuid
import zipfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.ai_matching import (
    AiMatchingClient,
    AiMatchingUnavailableError,
    ExtractedField,
    ParseRequest,
    StructuredExtraction,
)
from app.core.clock import Clock, utcnow
from app.core.config import Settings
from app.models.candidate_record import CandidateRecord
from app.models.confirmed_cv_facts import ConfirmedCvFacts
from app.models.cv_document import CvDocument
from app.models.cv_version import CvVersion
from app.models.enums import ParseStatus, TimelineEventType, ViewType
from app.services.errors import (
    CvFileTooLarge,
    CvStatusConflict,
    DependencyUnavailable,
    EmptyCvFile,
    Forbidden,
    NotFound,
    ParseTransitionNotPermitted,
    UnsupportedCvFileType,
    ValidationFailed,
)
from app.services.file_audit import FileViewAuditService
from app.services.object_storage import ObjectStore
from app.services.parse_status import ParseStatusMachine
from app.services.session import Role, Session
from app.services.timeline import TimelineService

logger = logging.getLogger(__name__)

PDF_TYPE = "application/pdf"
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
# The Accepted_File_Types (Requirement 2.1).
ACCEPTED_FILE_TYPES = frozenset({PDF_TYPE, DOCX_TYPE})

# Actor recorded on timeline entries for transitions this service applies on its
# own, e.g. when ai-matching-service is unavailable, and for reported outcomes.
SYSTEM_ACTOR = "system:candidate-service"
AI_MATCHING_ACTOR = "system:ai-matching-service"

_EVENT_FOR_STATUS = {
    ParseStatus.PARSING: TimelineEventType.CV_PARSING,
    ParseStatus.PARSED: TimelineEventType.CV_PARSED,
    ParseStatus.FAILED: TimelineEventType.CV_PARSE_FAILED,
    ParseStatus.CONFIRMED: TimelineEventType.CV_CONFIRMED,
}


@dataclass(frozen=True)
class UploadedFile:
    """An uploaded CV as received. ``data`` may be truncated just past the size bound."""

    file_name: str
    data: bytes


@dataclass(frozen=True)
class CvDocumentView:
    """A document with its versions (newest first) and their confirmed facts."""

    document: CvDocument
    record: CandidateRecord
    versions: Sequence[CvVersion]
    facts: Mapping[uuid.UUID, ConfirmedCvFacts]
    # The record's current CV-derived facts (9.4, 9.5); None until one is confirmed.
    current_facts: ConfirmedCvFacts | None


@dataclass(frozen=True)
class ExtractionView:
    version: CvVersion
    fields: Sequence[ExtractedField]
    corrections: Mapping[str, str]


@dataclass(frozen=True)
class FileAccess:
    url: str
    expires_in_seconds: int
    version: CvVersion
    record: CandidateRecord


def current_confirmed_facts(
    versions: Sequence[CvVersion],
    facts: Mapping[uuid.UUID, ConfirmedCvFacts],
    current_version_id: uuid.UUID | None,
) -> ConfirmedCvFacts | None:
    """The record's current CV-derived facts.

    The current version's facts once it is Confirmed (9.5); until then those of the
    most recently uploaded Confirmed version (9.4). Only Confirmed versions have
    facts (6.7).
    """
    ordered = sorted(
        versions,
        key=lambda v: (v.id == current_version_id, v.uploaded_at, v.created_at),
        reverse=True,
    )
    for version in ordered:
        if version.parse_status is ParseStatus.CONFIRMED and version.id in facts:
            return facts[version.id]
    return None


def detect_file_type(data: bytes) -> str | None:
    """Detect PDF or DOCX from the bytes themselves; the declared type is not trusted."""
    if data.startswith(b"%PDF-"):
        return PDF_TYPE
    if data.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                if "word/document.xml" in archive.namelist():
                    return DOCX_TYPE
        except zipfile.BadZipFile:
            return None
    return None


def validate_cv_file(data: bytes, *, max_bytes: int) -> str:
    """Return the detected type of an acceptable CV, or raise naming the violated rule.

    Zero bytes, then size, then type (Requirements 2.1, 2.3, 2.4, 2.5).
    """
    if not data:
        raise EmptyCvFile()
    if len(data) > max_bytes:
        raise CvFileTooLarge(max_bytes)
    detected = detect_file_type(data)
    if detected not in ACCEPTED_FILE_TYPES:
        raise UnsupportedCvFileType()
    return detected


def _clean_file_name(name: str) -> str:
    # Keep only the final path component; browsers may send a full client path.
    base = name.replace("\\", "/").rsplit("/", 1)[-1].strip()
    return (base or "cv")[:255]


class CvService:
    def __init__(
        self,
        db: AsyncSession,
        settings: Settings,
        store: ObjectStore,
        ai_matching: AiMatchingClient,
        clock: Clock = utcnow,
        audit: FileViewAuditService | None = None,
    ) -> None:
        self._db = db
        self._settings = settings
        self._store = store
        self._ai = ai_matching
        self._clock = clock
        self._machine = ParseStatusMachine()
        self._timeline = TimelineService(db)
        self._audit = audit or FileViewAuditService(db, settings, clock)

    # --- ownership -------------------------------------------------------------

    async def _own_record(self, session: Session, *, lock: bool = False) -> CandidateRecord:
        """The caller's current candidate record; 404 when the account has none."""
        query = select(CandidateRecord).where(
            CandidateRecord.account_identifier == session.account_identifier,
            CandidateRecord.is_current.is_(True),
            CandidateRecord.erased_at.is_(None),
        )
        if lock:
            query = query.with_for_update().execution_options(populate_existing=True)
        record = await self._db.scalar(query)
        if record is None:
            raise NotFound("No candidate record exists for this account.")
        return record

    async def _document_for(self, record_id: uuid.UUID) -> CvDocument | None:
        return await self._db.scalar(select(CvDocument).where(CvDocument.record_id == record_id))

    def visible_cv[*Ts](self, *, session: Session, query: Select[*Ts]) -> Select[*Ts]:
        """Row-level rule over a query joined to CandidateRecord (10.1, 10.2, 10.4).

        HL_Admin sees every candidate's CV data; anyone else only CV data of the
        record linked to their own Account_Identifier. Applied independently of
        the routers' role checks.
        """
        if session.is_admin:
            return query
        return query.where(CandidateRecord.account_identifier == session.account_identifier)

    async def _visible_version(
        self, session: Session, version_id: uuid.UUID, *, lock: bool = False
    ) -> tuple[CvVersion, CandidateRecord]:
        """One version and its record: 404 when missing, 403 when not the caller's (10.3)."""
        query = (
            select(CvVersion, CandidateRecord)
            .join(CvDocument, CvDocument.id == CvVersion.document_id)
            .join(CandidateRecord, CandidateRecord.id == CvDocument.record_id)
            .where(CvVersion.id == version_id, CandidateRecord.erased_at.is_(None))
        )
        if lock:
            query = query.with_for_update(of=CvVersion).execution_options(populate_existing=True)
        row = (await self._db.execute(query)).first()
        if row is None:
            raise NotFound()
        version, record = row
        if not session.is_admin and record.account_identifier != session.account_identifier:
            raise Forbidden()
        return version, record

    async def _owned_version(
        self, session: Session, version_id: uuid.UUID, *, lock: bool = False
    ) -> tuple[CvVersion, CandidateRecord]:
        """A version the calling Candidate owns; candidate-only actions (7.6)."""
        if session.role is not Role.CANDIDATE:
            raise Forbidden()
        return await self._visible_version(session, version_id, lock=lock)

    # --- status transitions ----------------------------------------------------

    async def _apply_status(
        self,
        version: CvVersion,
        record_id: uuid.UUID,
        target: ParseStatus,
        *,
        actor_id: str,
        detail: dict[str, object] | None = None,
    ) -> None:
        """Apply one permitted transition with its timeline entry; the caller commits.

        Raises ParseTransitionNotPermitted, changing nothing, otherwise (6.2-6.4).
        """
        current = version.parse_status
        self._machine.transition(current, target)
        now = self._clock()
        version.parse_status = target
        await self._timeline.append_cv_event(
            record_id=record_id,
            event_type=_EVENT_FOR_STATUS[target],
            from_parse_status=current,
            to_parse_status=target,
            actor_id=actor_id,
            at=now,
            detail={"version_id": str(version.id), "attempt": version.attempt, **(detail or {})},
        )

    # --- parse requests --------------------------------------------------------

    def callback_token(self, version_id: uuid.UUID, attempt: int) -> str:
        """Per-attempt capability ai-matching-service presents on the status callback."""
        key = self._settings.internal_callback_signing_key.encode()
        return hmac.new(key, f"{version_id}:{attempt}".encode(), hashlib.sha256).hexdigest()

    async def _dispatch_parse(self, version: CvVersion, record_id: uuid.UUID) -> None:
        """Request a Parse_Job for a version already moved to Parsing and committed.

        Parsing is committed first so the status callback can never arrive before
        it. When ai-matching-service is unavailable (timeout <= 30 s, transport
        error, non-success) the version moves to Failed; the Original_File and the
        upload metadata are untouched (5.1, 5.6, 8.2).
        """
        file_url = await self._store.presigned_url(
            ref=version.storage_ref, ttl_seconds=self._settings.presigned_url_ttl_seconds
        )
        token = self.callback_token(version.id, version.attempt)
        request = ParseRequest(
            cv_version_id=str(version.id),
            attempt=version.attempt,
            file_url=file_url,
            file_type=version.detected_file_type,
            callback_url=f"/internal/cv-versions/{version.id}/parse-status?token={token}",
        )
        try:
            await self._ai.request_parse(request)
        except AiMatchingUnavailableError:
            logger.warning("parse request for CV version %s failed", version.id)
            locked = await self._lock_version(version.id)
            # A callback may already have settled this attempt; only a version
            # still Parsing on the same attempt is failed here.
            if locked.parse_status is ParseStatus.PARSING and locked.attempt == version.attempt:
                await self._apply_status(
                    locked,
                    record_id,
                    ParseStatus.FAILED,
                    actor_id=SYSTEM_ACTOR,
                    detail={"reason": "parse_request_unavailable"},
                )
            await self._db.commit()

    async def _fetch_extraction(self, version: CvVersion) -> StructuredExtraction:
        try:
            extraction = await self._ai.get_structured_extraction(str(version.id))
        except AiMatchingUnavailableError as exc:
            raise DependencyUnavailable() from exc
        if extraction.cv_version_id != str(version.id):
            raise DependencyUnavailable()
        return extraction

    async def _lock_version(self, version_id: uuid.UUID) -> CvVersion:
        version = await self._db.scalar(
            select(CvVersion)
            .where(CvVersion.id == version_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if version is None:
            raise NotFound()
        return version

    # --- upload ----------------------------------------------------------------

    async def upload(self, *, session: Session, file: UploadedFile) -> CvVersion:
        """Store a CV as a new current version of the caller's own document.

        Nothing is stored and existing CV data is unchanged unless the caller is a
        Candidate uploading to their own record a non-empty PDF or DOCX within the
        size bound (1.3-1.5, 2.3-2.6). The version and its upload entry commit
        together (1.7); a parse is then requested (5.1).
        """
        if session.role is not Role.CANDIDATE:
            raise Forbidden("Only candidate accounts can upload a CV.")
        # Row lock on the record serializes concurrent uploads for one candidate.
        record = await self._own_record(session, lock=True)
        try:
            detected = validate_cv_file(file.data, max_bytes=self._settings.max_cv_file_size)
        except Exception:
            await self._db.rollback()  # release the row lock; nothing changed
            raise

        now = self._clock()
        version_id = uuid.uuid4()
        ref = await self._store.put(
            key=f"cv/{record.id}/{version_id}/original", data=file.data, content_type=detected
        )

        document = await self._document_for(record.id)
        if document is None:
            document = CvDocument(id=uuid.uuid4(), record_id=record.id, created_at=now)
            self._db.add(document)
            await self._db.flush()
        previous_version_id = document.current_version_id

        version = CvVersion(
            id=version_id,
            document_id=document.id,
            storage_ref=ref,
            original_file_name=_clean_file_name(file.file_name),
            detected_file_type=detected,
            file_size_bytes=len(file.data),
            uploaded_at=now,
            parse_status=ParseStatus.UPLOADED,
            attempt=1,
            created_at=now,
        )
        self._db.add(version)
        await self._db.flush()
        # The new version is current; prior versions stay untouched (9.1, 9.2).
        document.current_version_id = version.id

        reupload = previous_version_id is not None
        await self._timeline.append_cv_event(
            record_id=record.id,
            event_type=(
                TimelineEventType.CV_REUPLOADED if reupload else TimelineEventType.CV_UPLOADED
            ),
            from_parse_status=None,
            to_parse_status=ParseStatus.UPLOADED,
            actor_id=session.account_identifier,
            at=now,
            detail={
                "version_id": str(version.id),
                "previous_current_version_id": (
                    str(previous_version_id) if previous_version_id else None
                ),
                "current_version_id": str(version.id),
            },
        )
        await self._db.commit()

        await self._apply_status(
            version, record.id, ParseStatus.PARSING, actor_id=session.account_identifier
        )
        await self._db.commit()
        await self._dispatch_parse(version, record.id)
        return version

    # --- reported status (internal callback) -----------------------------------

    async def apply_reported_status(
        self, *, version_id: uuid.UUID, attempt: int, status: ParseStatus, token: str
    ) -> None:
        """Apply the terminal outcome ai-matching-service reports for one attempt.

        Idempotent: a repeated report for an already-applied (version, status) and a
        report for a superseded attempt are no-op successes, so retried callbacks
        never double-apply (5.4, 5.5, 8.1). ``token`` is the per-attempt capability
        sent on the parse request.
        """
        if not hmac.compare_digest(token, self.callback_token(version_id, attempt)):
            raise Forbidden()
        version = await self._lock_version(version_id)
        already_applied = version.parse_status is status or (
            status is ParseStatus.PARSED and version.parse_status is ParseStatus.CONFIRMED
        )
        if attempt != version.attempt or already_applied:
            await self._db.rollback()  # release the row lock; nothing changed
            return
        record_id = await self._db.scalar(
            select(CvDocument.record_id).where(CvDocument.id == version.document_id)
        )
        assert record_id is not None
        try:
            await self._apply_status(version, record_id, status, actor_id=AI_MATCHING_ACTOR)
        except ParseTransitionNotPermitted:
            await self._db.rollback()
            raise
        await self._db.commit()

    # --- reads -----------------------------------------------------------------

    async def _view(self, document: CvDocument, record: CandidateRecord) -> CvDocumentView:
        versions = (
            await self._db.scalars(
                select(CvVersion)
                .where(CvVersion.document_id == document.id)
                .order_by(CvVersion.uploaded_at.desc(), CvVersion.created_at.desc())
            )
        ).all()
        rows = (
            await self._db.scalars(
                select(ConfirmedCvFacts).where(
                    ConfirmedCvFacts.version_id.in_([v.id for v in versions])
                )
            )
        ).all()
        facts = {row.version_id: row for row in rows}
        return CvDocumentView(
            document=document,
            record=record,
            versions=versions,
            facts=facts,
            current_facts=current_confirmed_facts(versions, facts, document.current_version_id),
        )

    async def read_document(self, *, session: Session) -> CvDocumentView:
        """The caller's own CV document with every version's status (6.5)."""
        record = await self._own_record(session)
        row = (
            await self._db.execute(
                self.visible_cv(
                    session=session,
                    query=select(CvDocument, CandidateRecord)
                    .join(CandidateRecord, CandidateRecord.id == CvDocument.record_id)
                    .where(CvDocument.record_id == record.id),
                )
            )
        ).first()
        if row is None:
            raise NotFound("No CV has been uploaded yet.")
        document, owner = row
        return await self._view(document, owner)

    async def view_for_record(self, record: CandidateRecord) -> CvDocumentView | None:
        """The record's CV view, unaudited; None when no CV was uploaded.

        Used to compose the candidate file (candidate-file-and-admin-notes 2.1, 2.5):
        reads this service's own CV data only, never ai-matching-service.
        """
        document = await self._document_for(record.id)
        return await self._view(document, record) if document is not None else None

    async def read_document_admin(
        self, *, session: Session, record_id: uuid.UUID
    ) -> CvDocumentView:
        """Any candidate's CV document regardless of owner (10.4).

        Recorded as a ``cv`` view (candidate-file-and-admin-notes 9.2, 9.11).
        """
        if not session.is_admin:
            raise Forbidden()
        record = await self._db.scalar(
            select(CandidateRecord).where(
                CandidateRecord.id == record_id, CandidateRecord.erased_at.is_(None)
            )
        )
        if record is None:
            raise NotFound()
        view = await self.view_for_record(record)
        if view is None:
            raise NotFound("No CV has been uploaded yet.")
        await self._audit.record(
            admin_id=session.account_identifier, record_id=record.id, view_type=ViewType.CV
        )
        await self._audit.commit()
        return view

    async def read_extraction(self, *, session: Session, version_id: uuid.UUID) -> ExtractionView:
        """The Structured_Extraction of the caller's own Parsed version (7.1)."""
        version, _ = await self._owned_version(session, version_id)
        if version.parse_status is not ParseStatus.PARSED:
            raise CvStatusConflict(version.parse_status, "review the extracted data")
        extraction = await self._fetch_extraction(version)
        return ExtractionView(
            version=version, fields=extraction.fields, corrections=version.corrections or {}
        )

    # --- corrections, confirmation, retry ---------------------------------------

    @staticmethod
    def _check_correction_names(
        corrections: Mapping[str, str], extraction: StructuredExtraction
    ) -> None:
        names = {field.name for field in extraction.fields}
        unknown = sorted(set(corrections) - names)
        if unknown:
            raise ValidationFailed(
                f"Unknown extracted field(s): {', '.join(unknown)}.", field="corrections"
            )

    async def _lock_parsed(self, session: Session, version: CvVersion, action: str) -> CvVersion:
        """Re-read the version under a row lock; it must still be Parsed, same attempt."""
        attempt = version.attempt
        locked, _ = await self._owned_version(session, version.id, lock=True)
        if locked.parse_status is not ParseStatus.PARSED or locked.attempt != attempt:
            current = locked.parse_status  # read before rollback expires the instance
            await self._db.rollback()  # release the row lock; nothing changed
            raise CvStatusConflict(current, action)
        return locked

    async def submit_corrections(
        self, *, session: Session, version_id: uuid.UUID, corrections: Mapping[str, str]
    ) -> CvVersion:
        """Retain corrected values on the caller's own Parsed version (7.2, 7.6)."""
        version, _ = await self._owned_version(session, version_id)
        if version.parse_status is not ParseStatus.PARSED:
            raise CvStatusConflict(version.parse_status, "correct the extracted data")
        self._check_correction_names(corrections, await self._fetch_extraction(version))
        version = await self._lock_parsed(session, version, "correct the extracted data")
        version.corrections = {**(version.corrections or {}), **corrections}
        await self._db.commit()
        return version

    async def confirm(
        self, *, session: Session, version_id: uuid.UUID, corrections: Mapping[str, str]
    ) -> CvVersion:
        """Explicit confirmation: the only path to Confirmed_CV_Facts (3.4, 7.3, 7.4).

        Persists the extracted values with retained and submitted corrections
        applied, and Parsed -> Confirmed with one timeline entry, atomically (7.7).
        Not Parsed -> 409 naming the status (7.5); not the owner -> 403 (7.6); both
        leave the status and facts unchanged.
        """
        version, record = await self._owned_version(session, version_id)
        if version.parse_status is not ParseStatus.PARSED:
            raise CvStatusConflict(version.parse_status, "confirm")
        extraction = await self._fetch_extraction(version)
        self._check_correction_names(corrections, extraction)

        version = await self._lock_parsed(session, version, "confirm")
        applied = {**(version.corrections or {}), **corrections}
        facts = {field.name: field.value for field in extraction.fields}
        facts.update(applied)
        now = self._clock()
        self._db.add(
            ConfirmedCvFacts(id=uuid.uuid4(), version_id=version.id, facts=facts, confirmed_at=now)
        )
        version.corrections = applied or None
        await self._apply_status(
            version,
            record.id,
            ParseStatus.CONFIRMED,
            actor_id=session.account_identifier,
            detail={"corrected_fields": sorted(applied)},
        )
        await self._db.commit()
        await self._notify_profile_confirmed(record.id, version.id, now)
        return version

    async def _notify_profile_confirmed(
        self, record_id: uuid.UUID, facts_version_id: uuid.UUID, occurred_at: datetime
    ) -> None:
        """Tell ai-matching-service a Confirmed version exists (matching-and-scoring C3).

        Called only after the confirmation is committed, so matching can never see
        facts that are not yet canonical. A failure is logged and swallowed: the
        Candidate's confirmation never depends on matching being up, and the
        matching reconcile picks the record up later.
        """
        try:
            await self._ai.notify_profile_confirmed(
                record_id=record_id, facts_version_id=facts_version_id, occurred_at=occurred_at
            )
        except AiMatchingUnavailableError:
            logger.warning(
                "profile-confirmed notification for record %s (facts version %s) failed",
                record_id,
                facts_version_id,
            )

    async def retry(self, *, session: Session, version_id: uuid.UUID) -> CvVersion:
        """Failed -> Parsing as a new attempt for the same version (8.3)."""
        version, record = await self._owned_version(session, version_id, lock=True)
        if version.parse_status is not ParseStatus.FAILED:
            current = version.parse_status  # read before rollback expires the instance
            await self._db.rollback()  # release the row lock; nothing changed
            raise CvStatusConflict(current, "retry parsing")
        version.attempt += 1
        await self._apply_status(
            version, record.id, ParseStatus.PARSING, actor_id=session.account_identifier
        )
        await self._db.commit()
        await self._dispatch_parse(version, record.id)
        return version

    # --- Original_File access ---------------------------------------------------

    async def file_access(
        self, *, session: Session, record_id: uuid.UUID | None, version_id: uuid.UUID
    ) -> FileAccess:
        """A time-limited URL, minted only after the ownership or HL_Admin rule (10.5).

        ``record_id`` is given on the admin path and must own the version; an admin
        grant is recorded as a ``cv_original_file`` view with the version id
        (candidate-file-and-admin-notes 2.6, 9.3).
        """
        if record_id is not None:
            if not session.is_admin:
                raise Forbidden()
            version, record = await self._visible_version(session, version_id)
            if record.id != record_id:
                raise NotFound()
        else:
            version, record = await self._owned_version(session, version_id)
        ttl = self._settings.presigned_url_ttl_seconds
        url = await self._store.presigned_url(ref=version.storage_ref, ttl_seconds=ttl)
        if record_id is not None:
            await self._audit.record(
                admin_id=session.account_identifier,
                record_id=record.id,
                view_type=ViewType.CV_ORIGINAL_FILE,
                cv_version_id=version.id,
            )
            await self._audit.commit()
        return FileAccess(url=url, expires_in_seconds=ttl, version=version, record=record)
