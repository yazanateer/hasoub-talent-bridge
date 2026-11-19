"""Candidate_Threads: start, post, list and read (threads Requirements 1 to 4, 10, 11).

No FastAPI imports. Every operation re-checks the acting Role here (the router
checks it too, 4.1) and applies the row-level rule: a Candidate reaches only the
Threads of the Candidate_Record linked to the Session; HL_Admins reach any
non-erased record. A missing object and one outside the caller's scope raise the
same NotFound (2.5, 3.7, 20.6). The addressed object is looked up before the
request body is validated (20.14).

Writes lock the Candidate_Record row ``FOR UPDATE`` first, the same lock Erasure
takes, so a write racing with Erasure either commits before it (and is erased
with the record) or finds the record erased and fails with NotFound (18.10). A
post then locks the thread row and assigns ``message_count + 1`` as its position,
so concurrent posts get distinct positions and none is lost (2.10). Author,
Author_Label, timestamp and position come from the Session and the server clock
only (1.11, 2.12, 11.8). Reads never write (3.8).
"""

import logging
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock, utcnow
from app.models.candidate_record import CandidateRecord
from app.models.candidate_thread import (
    LABEL_CANDIDATE,
    LABEL_HL,
    CandidateThread,
    CandidateThreadMessage,
)
from app.schemas.thread import MessageIn, ThreadStartIn, supplied_forbidden_fields
from app.services.errors import Forbidden, NotFound, ThreadWriteFailed
from app.services.session import Role, Session
from app.services.thread_cursor import (
    check_page_size,
    decode_cursor,
    decode_page_token,
    encode_cursor,
    encode_page_token,
    parse_input,
)

logger = logging.getLogger(__name__)

_LABELS = {Role.HL_ADMIN: LABEL_HL, Role.CANDIDATE: LABEL_CANDIDATE}


@dataclass(frozen=True)
class MessageCommitted:
    """A Message whose transaction committed; the input to notification dispatch (14.8).

    Identifiers only: no body and no subject.
    """

    thread_id: uuid.UUID
    message_id: uuid.UUID
    record_id: uuid.UUID
    author_account_id: str
    author_label: str


AfterCommit = Callable[[MessageCommitted], Awaitable[None]]


@dataclass(frozen=True)
class StartResult:
    thread: CandidateThread
    message: CandidateThreadMessage


@dataclass(frozen=True)
class ThreadPage:
    threads: Sequence[CandidateThread]
    next_page_token: str | None


@dataclass(frozen=True)
class MessagePage:
    thread: CandidateThread
    messages: Sequence[CandidateThreadMessage]
    cursor: str | None
    next_cursor: str | None


def _label_for(session: Session) -> str:
    label = _LABELS.get(session.role)
    if label is None:
        # A Referrer (or any other Role) is never a Candidate_Thread participant (10.6).
        raise Forbidden()
    return label


class ThreadHooks:
    """In-transaction extension points: the timeline and the read audit plug in here.

    The defaults do nothing. ``on_started`` and ``on_posted`` run inside the write
    transaction before commit, so a failure rolls the whole action back (12.4).
    """

    async def on_started(
        self,
        db: AsyncSession,
        *,
        record: CandidateRecord,
        thread: CandidateThread,
        message: CandidateThreadMessage,
    ) -> None:
        return None

    async def on_posted(
        self,
        db: AsyncSession,
        *,
        record: CandidateRecord,
        thread: CandidateThread,
        message: CandidateThreadMessage,
    ) -> None:
        return None

    async def on_read(
        self, db: AsyncSession, *, session: Session, record: CandidateRecord, page: MessagePage
    ) -> None:
        return None


class ThreadService:
    def __init__(
        self,
        db: AsyncSession,
        clock: Clock = utcnow,
        *,
        after_commit: AfterCommit | None = None,
        hooks: ThreadHooks | None = None,
    ) -> None:
        self._db = db
        self._clock = clock
        self._after_commit = after_commit
        self._hooks = hooks or ThreadHooks()

    # Access.

    def _check_role(self, session: Session, record_id: uuid.UUID | None) -> None:
        """Admins address a record by id; Candidates never do (1.3, 4.5)."""
        _label_for(session)
        if session.is_admin and record_id is None:
            raise Forbidden()
        if not session.is_admin and record_id is not None:
            raise Forbidden()

    def _record_query(self, session: Session, record_id: uuid.UUID | None) -> Any:
        query = select(CandidateRecord).where(CandidateRecord.erased_at.is_(None))
        if session.is_admin:
            return query.where(CandidateRecord.id == record_id)
        return query.where(
            CandidateRecord.account_identifier == session.account_identifier,
            CandidateRecord.is_current.is_(True),
        )

    async def _record(
        self, session: Session, record_id: uuid.UUID | None, *, lock: bool = False
    ) -> CandidateRecord:
        query = self._record_query(session, record_id)
        if lock:
            query = query.with_for_update()
        record: CandidateRecord | None = await self._db.scalar(query)
        if record is None:
            raise NotFound()
        return record

    async def _thread(
        self, record: CandidateRecord, thread_id: uuid.UUID, *, lock: bool = False
    ) -> CandidateThread:
        query = select(CandidateThread).where(
            CandidateThread.id == thread_id, CandidateThread.candidate_record_id == record.id
        )
        if lock:
            query = query.with_for_update()
        thread = await self._db.scalar(query)
        if thread is None:
            raise NotFound()
        return thread

    async def _abort(self) -> None:
        await self._db.rollback()

    # Writes.

    async def start(
        self, *, session: Session, record_id: uuid.UUID | None, payload: object
    ) -> StartResult:
        """Create a Thread and its first Message atomically (1.1, 1.2, 1.10)."""
        self._check_role(session, record_id)
        label = _label_for(session)
        try:
            record = await self._record(session, record_id, lock=True)
            if (
                isinstance(payload, dict)
                and not session.is_admin
                and supplied_forbidden_fields(payload)
            ):
                raise Forbidden()
            data = parse_input(ThreadStartIn, payload)
            existing = await self._find_started(record, session, data.post_key)
            if existing is not None:
                # Nothing was written; end the transaction without expiring the result.
                await self._db.commit()
                return existing
            now = self._clock()
            thread = CandidateThread(
                id=uuid.uuid4(),
                candidate_record_id=record.id,
                subject=data.subject,
                created_by_account_id=session.account_identifier,
                created_by_label=label,
                created_at=now,
                last_message_at=now,
                message_count=1,
            )
            message = CandidateThreadMessage(
                id=uuid.uuid4(),
                thread_id=thread.id,
                position=1,
                author_account_id=session.account_identifier,
                author_label=label,
                body=data.body,
                post_key=data.post_key,
                created_at=now,
            )
            self._db.add(thread)
            await self._db.flush()
            self._db.add(message)
            await self._db.flush()
            await self._hooks.on_started(self._db, record=record, thread=thread, message=message)
        except Exception:
            await self._abort()
            raise
        await self._commit()
        await self._notify(record, message)
        return StartResult(thread=thread, message=message)

    async def _find_started(
        self, record: CandidateRecord, session: Session, post_key: str
    ) -> StartResult | None:
        """A resubmitted start (same author, same Post_Key) resolves to its Thread."""
        row = (
            await self._db.execute(
                select(CandidateThread, CandidateThreadMessage)
                .join(
                    CandidateThreadMessage, CandidateThreadMessage.thread_id == CandidateThread.id
                )
                .where(
                    CandidateThread.candidate_record_id == record.id,
                    CandidateThreadMessage.position == 1,
                    CandidateThreadMessage.author_account_id == session.account_identifier,
                    CandidateThreadMessage.post_key == post_key,
                )
            )
        ).first()
        return None if row is None else StartResult(thread=row[0], message=row[1])

    async def post(
        self,
        *,
        session: Session,
        record_id: uuid.UUID | None,
        thread_id: uuid.UUID,
        payload: object,
    ) -> CandidateThreadMessage:
        """Append one Message, or return the original for a repeated Post_Key (2.1, 2.2, 2.8)."""
        self._check_role(session, record_id)
        label = _label_for(session)
        try:
            record = await self._record(session, record_id, lock=True)
            thread = await self._thread(record, thread_id, lock=True)
            data = parse_input(MessageIn, payload)
            existing = await self._db.scalar(
                select(CandidateThreadMessage).where(
                    CandidateThreadMessage.thread_id == thread.id,
                    CandidateThreadMessage.author_account_id == session.account_identifier,
                    CandidateThreadMessage.post_key == data.post_key,
                )
            )
            if existing is not None:
                # No second Message, timeline entry or notification (2.8, 12.10).
                # Nothing was written; end the transaction without expiring the result.
                await self._db.commit()
                return existing
            # Timestamps never decrease with increasing position (11.8).
            now = max(self._clock(), thread.last_message_at)
            message = CandidateThreadMessage(
                id=uuid.uuid4(),
                thread_id=thread.id,
                position=thread.message_count + 1,
                author_account_id=session.account_identifier,
                author_label=label,
                body=data.body,
                post_key=data.post_key,
                created_at=now,
            )
            self._db.add(message)
            thread.message_count += 1
            thread.last_message_at = now
            await self._db.flush()
            await self._hooks.on_posted(self._db, record=record, thread=thread, message=message)
        except Exception:
            await self._abort()
            raise
        await self._commit()
        await self._notify(record, message)
        return message

    async def _commit(self) -> None:
        try:
            await self._db.commit()
        except IntegrityError as exc:
            await self._abort()
            raise ThreadWriteFailed() from exc
        except SQLAlchemyError as exc:
            await self._abort()
            raise ThreadWriteFailed() from exc

    async def _notify(self, record: CandidateRecord, message: CandidateThreadMessage) -> None:
        """Post-commit only (14.8); a failure never reaches the author (14.10)."""
        if self._after_commit is None:
            return
        try:
            await self._after_commit(
                MessageCommitted(
                    thread_id=message.thread_id,
                    message_id=message.id,
                    record_id=record.id,
                    author_account_id=message.author_account_id,
                    author_label=message.author_label,
                )
            )
        except Exception:
            logger.exception("thread notification dispatch failed for message %s", message.id)

    # Reads.

    async def list_threads(
        self,
        *,
        session: Session,
        record_id: uuid.UUID | None,
        page_size: int | None = None,
        page_token: str | None = None,
    ) -> ThreadPage:
        """Last-Message time descending, id ascending; pages of at most 100 (3.1, 3.2, 3.11)."""
        self._check_role(session, record_id)
        record = await self._record(session, record_id)
        size = check_page_size(page_size)
        query = select(CandidateThread).where(CandidateThread.candidate_record_id == record.id)
        if page_token is not None:
            at, last_id = decode_page_token(page_token, scope=record.id)
            query = query.where(
                or_(
                    CandidateThread.last_message_at < at,
                    and_(CandidateThread.last_message_at == at, CandidateThread.id > last_id),
                )
            )
        rows = (
            await self._db.scalars(
                query.order_by(CandidateThread.last_message_at.desc(), CandidateThread.id).limit(
                    size + 1
                )
            )
        ).all()
        threads = rows[:size]
        token = (
            encode_page_token(record.id, threads[-1].last_message_at, threads[-1].id)
            if len(rows) > size
            else None
        )
        return ThreadPage(threads=threads, next_page_token=token)

    async def read(
        self,
        *,
        session: Session,
        record_id: uuid.UUID | None,
        thread_id: uuid.UUID,
        cursor: str | None = None,
        page_size: int | None = None,
    ) -> MessagePage:
        """One page of Messages in position order, after ``cursor`` when given (3.3, 3.4)."""
        self._check_role(session, record_id)
        record = await self._record(session, record_id)
        thread = await self._thread(record, thread_id)
        size = check_page_size(page_size)
        after = (
            0
            if cursor is None
            else decode_cursor(cursor, thread_id=thread.id, message_count=thread.message_count)
        )
        rows = (
            await self._db.scalars(
                select(CandidateThreadMessage)
                .where(
                    CandidateThreadMessage.thread_id == thread.id,
                    CandidateThreadMessage.position > after,
                )
                .order_by(CandidateThreadMessage.position)
                .limit(size + 1)
            )
        ).all()
        messages = rows[:size]
        page_cursor = encode_cursor(thread.id, messages[-1].position) if messages else cursor
        next_cursor = page_cursor if len(rows) > size else None
        page = MessagePage(
            thread=thread, messages=messages, cursor=page_cursor, next_cursor=next_cursor
        )
        await self._hooks.on_read(self._db, session=session, record=record, page=page)
        return page
