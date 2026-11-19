"""candidate-service's in-transaction thread hooks: timeline entries and read audit.

Each write appends exactly one Candidate_Timeline entry in the transaction of the
thread start or the post, so the entry and the Message commit together or not at
all (12.1, 12.2, 12.4). The entry carries the Thread id and Author_Label in
``detail``, the author as actor and the Message's timestamp; never a body or a
subject (12.3). Resubmissions and rejected requests never reach these hooks
(12.10), and reads append no timeline entry (12.9).

An HL_Admin response that returns one or more Messages appends exactly one
File_View_Audit_Log entry of View_Type ``threads`` (actor, record, time; no thread
id, subject or body) and commits it before the Messages are returned. If it
cannot be written the caller gets AuditUnavailable and no Message (5.3, 5.5, 5.6).
Candidate reads, empty pages, posts and summaries are never audited (5.4).
"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock, utcnow
from app.core.config import Settings
from app.models.candidate_record import CandidateRecord
from app.models.candidate_thread import CandidateThread, CandidateThreadMessage
from app.models.enums import TimelineEventType, ViewType
from app.services.file_audit import FileViewAuditService
from app.services.session import Session
from app.services.threads import MessagePage, ThreadHooks
from app.services.timeline import TimelineService


async def _append(
    db: AsyncSession,
    record: CandidateRecord,
    thread: CandidateThread,
    message: CandidateThreadMessage,
    event_type: TimelineEventType,
) -> None:
    await TimelineService(db).append(
        record_id=record.id,
        event_type=event_type,
        from_state=None,
        to_state=None,
        actor_id=message.author_account_id,
        at=message.created_at,
        detail={"thread_id": str(thread.id), "author_label": message.author_label},
    )


class CandidateThreadHooks(ThreadHooks):
    def __init__(self, settings: Settings, clock: Clock = utcnow) -> None:
        self._settings = settings
        self._clock = clock

    async def on_read(
        self, db: AsyncSession, *, session: Session, record: CandidateRecord, page: MessagePage
    ) -> None:
        if not session.is_admin or not page.messages:
            return
        audit = FileViewAuditService(db, self._settings, self._clock)
        await audit.record(
            admin_id=session.account_identifier, record_id=record.id, view_type=ViewType.THREADS
        )
        await audit.commit()

    async def on_started(
        self,
        db: AsyncSession,
        *,
        record: CandidateRecord,
        thread: CandidateThread,
        message: CandidateThreadMessage,
    ) -> None:
        # Thread_Started only: the first Message gets no Thread_Message_Posted (12.1).
        await _append(db, record, thread, message, TimelineEventType.THREAD_STARTED)

    async def on_posted(
        self,
        db: AsyncSession,
        *,
        record: CandidateRecord,
        thread: CandidateThread,
        message: CandidateThreadMessage,
    ) -> None:
        await _append(db, record, thread, message, TimelineEventType.THREAD_MESSAGE_POSTED)
