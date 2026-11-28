"""Erasure on fulfilment (candidate-file-and-admin-notes, Requirements 13 and 14).

A resumable, idempotent pipeline rather than one transaction, because object
storage and ai-matching-service cannot join a database transaction:

1. start: Requested -> Erasing, capturing what later steps need (one transaction);
2. files: delete every Original_File; references stay in the database until 3;
3. local: one atomic transaction erasing every local item of 13.4 and turning the
   record into an inert shell (13.15);
4. downstream: ask ai-matching-service to erase its artifacts (13.5);
5. finish: Completed with a tombstone and a best-effort notice (13.6, 13.13), or
   Completed_Pending_Downstream keeping the ids to retry (13.7).

Every failure leaves a status from which ``retry`` resumes at the first step not
yet done (design D2). This is the only caller of the two scrub functions and,
besides app/services/admin_notes.py, the only module touching HumanOnlyNote.
"""

import logging
import uuid
from datetime import datetime

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.ai_matching import AiMatchingClient, AiMatchingUnavailableError, ErasureRequest
from app.clients.identity import RecipientResolver
from app.core.clock import Clock, utcnow
from app.core.config import Settings
from app.models.ai_usable_note import AiUsableNote
from app.models.candidate_record import CandidateRecord
from app.models.candidate_thread import CandidateThread, CandidateThreadMessage
from app.models.confirmed_cv_facts import ConfirmedCvFacts
from app.models.cv_document import CvDocument
from app.models.cv_version import CvVersion
from app.models.declined_retention import DeclinedErasureRetention
from app.models.deletion_request import DeletionRequest
from app.models.enums import DeletionStatus, LifecycleState
from app.models.erasure_tombstone import ErasureTombstone
from app.models.human_only_note import HumanOnlyNote
from app.models.meeting import Meeting, MeetingOutcome, MeetingRescheduleRequest
from app.models.meeting_reminder import MeetingReminder
from app.models.scheduling_request import SchedulingRequest, SchedulingSlot
from app.models.thread_notification import (
    ThreadNotificationPendingMessage,
    ThreadNotificationState,
)
from app.services.deletion import append_status_entry, apply_transition
from app.services.errors import (
    DeletionNotFulfillable,
    DeletionNotRetryable,
    ErasureStorageFailed,
    Forbidden,
    NotFound,
)
from app.services.file_audit import FileViewAuditService
from app.services.notifications import Notifier
from app.services.object_storage import ObjectStore
from app.services.session import Session
from app.services.timeline import TimelineService

logger = logging.getLogger(__name__)

DEFAULT_NOTICE_LOCALE = "en"
STORAGE_FAILED = "storage_delete_failed"
LOCAL_FAILED = "local_erasure_failed"
DOWNSTREAM_FAILED = "ai_matching_unavailable"


def _require_admin(session: Session) -> None:
    if not session.is_admin:
        raise Forbidden()


def overwrite_into_shell(record: CandidateRecord, at: datetime) -> None:
    """Overwrite every personal column; ``erased_at`` makes every query skip the row.

    The '' and 0 placeholders exist only because those columns are NOT NULL.
    ``lifecycle_state`` is kept (design D3).
    """
    record.full_name = ""
    record.contact_email = ""
    record.phone_number = ""
    record.location = ""
    record.years_experience = 0
    record.desired_title = None
    record.key_skills = None
    record.preferred_languages = None
    record.profile_url = None
    record.summary = None
    record.decline_message = None
    record.declined_at = None
    record.account_identifier = f"erased:{record.id}"
    record.is_current = False
    record.erased_at = at
    record.updated_at = at


async def erase_scheduling(db: AsyncSession, record_id: uuid.UUID) -> None:
    """Remove the record's one-on-one-scheduling data (13.4).

    It holds the Outcome_Write_Up, meeting addresses and phone numbers, and the
    Candidate's own cancel and reschedule reasons; pending reminders would still
    email the erased Candidate. Deleted children first; ``replaces_meeting_id``
    is cleared first because requests and meetings reference each other.
    """
    requests = select(SchedulingRequest.id).where(SchedulingRequest.record_id == record_id)
    meetings = select(Meeting.id).where(Meeting.record_id == record_id)
    await db.execute(
        update(SchedulingRequest)
        .where(SchedulingRequest.record_id == record_id)
        .values(replaces_meeting_id=None)
    )
    await db.execute(delete(MeetingReminder).where(MeetingReminder.meeting_id.in_(meetings)))
    await db.execute(delete(MeetingOutcome).where(MeetingOutcome.meeting_id.in_(meetings)))
    await db.execute(
        delete(MeetingRescheduleRequest).where(MeetingRescheduleRequest.meeting_id.in_(meetings))
    )
    await db.execute(delete(Meeting).where(Meeting.record_id == record_id))
    await db.execute(delete(SchedulingSlot).where(SchedulingSlot.request_id.in_(requests)))
    await db.execute(delete(SchedulingRequest).where(SchedulingRequest.record_id == record_id))


async def erase_threads(db: AsyncSession, record_id: uuid.UUID) -> None:
    """Remove the record's Candidate_Threads (threads Requirement 18).

    Every Thread and subject, every Message (body, author id and label) and every
    Notification_State with its collected Messages, for the Candidate and for each
    HL recipient (18.1). Deleting the open windows means no Immediate or Digest
    notification is sent for the record afterwards, even one already due (15.16,
    18.3). Core deletes, inside the caller's erasure transaction (18.5); the ORM
    append-only guard on Messages stays in force everywhere else. job-service is
    never called: no Candidate data lives in Referrer_Threads (18.8).
    """
    threads = select(CandidateThread.id).where(CandidateThread.candidate_record_id == record_id)
    states = select(ThreadNotificationState.id).where(
        ThreadNotificationState.thread_id.in_(threads)
    )
    await db.execute(
        delete(ThreadNotificationPendingMessage).where(
            ThreadNotificationPendingMessage.state_id.in_(states)
        )
    )
    await db.execute(
        delete(ThreadNotificationState).where(ThreadNotificationState.thread_id.in_(threads))
    )
    await db.execute(
        delete(CandidateThreadMessage).where(CandidateThreadMessage.thread_id.in_(threads))
    )
    await db.execute(
        delete(CandidateThread).where(CandidateThread.candidate_record_id == record_id)
    )


class ErasureService:
    def __init__(
        self,
        db: AsyncSession,
        *,
        settings: Settings,
        store: ObjectStore,
        ai_matching: AiMatchingClient,
        notifier: Notifier,
        recipients: RecipientResolver | None = None,
        clock: Clock = utcnow,
    ) -> None:
        self._db = db
        self._settings = settings
        self._store = store
        self._ai = ai_matching
        self._notifier = notifier
        self._recipients = recipients
        self._clock = clock
        self._timeline = TimelineService(db)
        self._audit = FileViewAuditService(db, settings, clock)

    async def _lock_request(self, request_id: uuid.UUID) -> DeletionRequest:
        request = await self._db.scalar(
            select(DeletionRequest)
            .where(DeletionRequest.id == request_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if request is None:
            await self._db.rollback()
            raise NotFound()
        return request

    async def _load_request(self, request_id: uuid.UUID) -> DeletionRequest | None:
        return await self._db.scalar(
            select(DeletionRequest)
            .where(DeletionRequest.id == request_id)
            .execution_options(populate_existing=True)
        )

    async def _lock_record(self, record_id: uuid.UUID) -> CandidateRecord:
        record = await self._db.scalar(
            select(CandidateRecord)
            .where(CandidateRecord.id == record_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        assert record is not None  # deletion_request.record_id is a foreign key
        return record

    async def _notice_locale(self, record_id: uuid.UUID) -> str:
        """Best effort, before any row lock is taken; ``en`` when unresolved."""
        account = await self._db.scalar(
            select(CandidateRecord.account_identifier).where(CandidateRecord.id == record_id)
        )
        await self._db.rollback()  # end the read; the start step opens its own transaction
        if self._recipients is None or account is None:
            return DEFAULT_NOTICE_LOCALE
        try:
            recipient = await self._recipients.resolve(account)
        except Exception:
            logger.warning("notice locale for record %s not resolved", record_id)
            return DEFAULT_NOTICE_LOCALE
        return recipient.locale if recipient is not None else DEFAULT_NOTICE_LOCALE

    async def _purge_expired_retention(self, now: datetime) -> None:
        # Lazy purge (design D5): retention outlives nothing past the cooling period.
        await self._db.execute(
            delete(DeclinedErasureRetention).where(
                DeclinedErasureRetention.declined_at <= now - self._settings.cooling_period
            )
        )

    # --- public actions -------------------------------------------------------

    async def fulfil(self, *, session: Session, request_id: uuid.UUID) -> DeletionRequest:
        """Requested -> Erasing, then run the pipeline (13.1). Anything else is 409 (13.2)."""
        _require_admin(session)
        record_id = await self._db.scalar(
            select(DeletionRequest.record_id).where(DeletionRequest.id == request_id)
        )
        if record_id is None:
            await self._db.rollback()
            raise NotFound()
        locale = await self._notice_locale(record_id)

        request = await self._lock_request(request_id)
        if request.status is not DeletionStatus.REQUESTED:
            current = request.status
            await self._db.rollback()
            raise DeletionNotFulfillable(current)
        record = await self._lock_record(request.record_id)
        version_ids = (
            await self._db.scalars(
                select(CvVersion.id)
                .join(CvDocument, CvDocument.id == CvVersion.document_id)
                .where(CvDocument.record_id == record.id)
            )
        ).all()
        now = self._clock()
        try:
            request.pending_notification_email = record.contact_email or None
            request.pending_notification_locale = locale
            request.downstream_cv_version_ids = [str(vid) for vid in version_ids]
            # The record's identifier is overwritten in the local step, so the
            # downstream call (and any retry of it) reads it from here.
            request.downstream_account_identifier = record.account_identifier
            request.fulfilled_by = session.account_identifier
            apply_transition(request, DeletionStatus.ERASING, now)
            await self._db.flush()
            await append_status_entry(
                self._timeline, request, actor_id=session.account_identifier, at=now
            )
            await self._purge_expired_retention(now)
            await self._db.commit()
        except Exception:
            await self._db.rollback()
            raise
        return await self._resume_erasing(session=session, request_id=request.id)

    async def retry(self, *, session: Session, request_id: uuid.UUID) -> DeletionRequest:
        """Resume at the first step not yet done (13.8, 13.9, design D2)."""
        _require_admin(session)
        request = await self._load_request(request_id)
        if request is None:
            raise NotFound()
        status = request.status
        if status is DeletionStatus.COMPLETED:
            return request
        await self._db.rollback()
        if status is DeletionStatus.ERASING:
            return await self._resume_erasing(session=session, request_id=request_id)
        if status is DeletionStatus.COMPLETED_PENDING_DOWNSTREAM:
            return await self._downstream_and_finish(session=session, request_id=request_id)
        raise DeletionNotRetryable(status)

    # --- pipeline steps -------------------------------------------------------

    async def _resume_erasing(self, *, session: Session, request_id: uuid.UUID) -> DeletionRequest:
        request = await self._load_request(request_id)
        assert request is not None
        record_id = request.record_id
        await self._db.rollback()
        await self._delete_files(request_id=request_id, record_id=record_id)
        await self._erase_locally(request_id=request_id, record_id=record_id)
        return await self._downstream_and_finish(session=session, request_id=request_id)

    async def _record_error(self, request_id: uuid.UUID, code: str) -> None:
        request = await self._lock_request(request_id)
        request.last_error_code = code
        await self._db.commit()

    async def _delete_files(self, *, request_id: uuid.UUID, record_id: uuid.UUID) -> None:
        """Step 2: every stored Original_File; references stay until step 3 (13.10)."""
        refs = (
            await self._db.scalars(
                select(CvVersion.storage_ref)
                .join(CvDocument, CvDocument.id == CvVersion.document_id)
                .where(CvDocument.record_id == record_id)
            )
        ).all()
        await self._db.rollback()
        try:
            for ref in refs:
                await self._store.delete(ref=ref)  # a missing object is success
        except Exception as exc:
            logger.warning("erasure of stored CV files failed for request %s", request_id)
            await self._record_error(request_id, STORAGE_FAILED)
            raise ErasureStorageFailed() from exc

    async def _erase_locally(self, *, request_id: uuid.UUID, record_id: uuid.UUID) -> None:
        """Step 3: one transaction; all of 13.4 is erased or none of it (13.15)."""
        try:
            record = await self._lock_record(record_id)
            if record.erased_at is not None:
                await self._db.rollback()  # already done: idempotent (13.9)
                return
            now = self._clock()
            documents = select(CvDocument.id).where(CvDocument.record_id == record_id)
            versions = select(CvVersion.id).where(CvVersion.document_id.in_(documents))
            await self._db.execute(
                delete(ConfirmedCvFacts).where(ConfirmedCvFacts.version_id.in_(versions))
            )
            await self._db.execute(
                update(CvDocument)
                .where(CvDocument.record_id == record_id)
                .values(current_version_id=None)
            )
            await self._db.execute(delete(CvVersion).where(CvVersion.document_id.in_(documents)))
            await self._db.execute(delete(CvDocument).where(CvDocument.record_id == record_id))
            await self._db.execute(delete(AiUsableNote).where(AiUsableNote.record_id == record_id))
            await self._db.execute(
                delete(HumanOnlyNote).where(HumanOnlyNote.record_id == record_id)
            )
            await erase_scheduling(self._db, record_id)
            await erase_threads(self._db, record_id)
            await self._timeline.scrub_for_erasure(
                record_id=record_id, candidate_actor_id=record.account_identifier
            )
            await self._audit.scrub_cv_references(record_id=record_id)
            if record.lifecycle_state is LifecycleState.DECLINED:
                # Only the account and decline time, for the cooling period (14.2).
                self._db.add(
                    DeclinedErasureRetention(
                        record_id=record_id,
                        account_identifier=record.account_identifier,
                        declined_at=record.declined_at or record.updated_at,
                    )
                )
            overwrite_into_shell(record, now)
            await self._db.commit()
        except Exception:
            await self._db.rollback()
            logger.warning("local erasure failed for request %s", request_id)
            await self._record_error(request_id, LOCAL_FAILED)
            raise

    async def _downstream_and_finish(
        self, *, session: Session, request_id: uuid.UUID
    ) -> DeletionRequest:
        """Step 4 and 5: the ai-matching-service erasure, then the final status."""
        request = await self._load_request(request_id)
        assert request is not None
        erasure = ErasureRequest(
            erasure_id=str(request.id),
            record_id=str(request.record_id),
            cv_version_ids=list(request.downstream_cv_version_ids or []),
            account_identifier=request.downstream_account_identifier,
        )
        await self._db.rollback()
        try:
            await self._ai.erase_artifacts(erasure)
        except AiMatchingUnavailableError:
            logger.warning("ai-matching-service erasure failed for request %s", request_id)
            return await self._finish_pending(session=session, request_id=request_id)
        return await self._finish_completed(session=session, request_id=request_id)

    async def _finish_pending(self, *, session: Session, request_id: uuid.UUID) -> DeletionRequest:
        """5b: keep the ids to retry; local erasure is never reverted (13.7)."""
        request = await self._lock_request(request_id)
        request.last_error_code = DOWNSTREAM_FAILED
        try:
            if request.status is DeletionStatus.ERASING:
                now = self._clock()
                apply_transition(request, DeletionStatus.COMPLETED_PENDING_DOWNSTREAM, now)
                await self._db.flush()
                await append_status_entry(
                    self._timeline, request, actor_id=session.account_identifier, at=now
                )
            await self._db.commit()
        except Exception:
            await self._db.rollback()
            raise
        return request

    async def _finish_completed(
        self, *, session: Session, request_id: uuid.UUID
    ) -> DeletionRequest:
        """5a: Completed, tombstone, address cleared in the same commit, then the notice."""
        request = await self._lock_request(request_id)
        if request.status is DeletionStatus.COMPLETED:
            return request  # a concurrent retry finished first (13.9)
        email = request.pending_notification_email
        locale = request.pending_notification_locale
        now = self._clock()
        try:
            apply_transition(request, DeletionStatus.COMPLETED, now)
            request.completed_at = now
            request.downstream_cv_version_ids = None
            request.downstream_account_identifier = None
            request.pending_notification_email = None
            request.pending_notification_locale = None
            request.last_error_code = None
            tombstone = await self._db.get(ErasureTombstone, request.record_id)
            if tombstone is None:
                self._db.add(
                    ErasureTombstone(
                        record_id=request.record_id,
                        erased_at=now,
                        fulfilled_by=request.fulfilled_by or session.account_identifier,
                        deletion_request_id=request.id,
                    )
                )
            await self._db.flush()
            await append_status_entry(
                self._timeline, request, actor_id=session.account_identifier, at=now
            )
            await self._db.commit()
        except Exception:
            await self._db.rollback()
            raise
        if email:
            try:
                await self._notifier.notify_erasure_completed(
                    contact_email=email, locale=locale, deletion_request_id=str(request.id)
                )
            except Exception:
                # The status stays Completed (13.14); the address is never logged.
                logger.warning("erasure notice for request %s failed", request.id)
        return request
