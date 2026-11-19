"""Referrer_Threads: start, post, list, read and Thread_Events (threads Requirements 6 to 9, 13).

No FastAPI imports. Every operation re-checks the Role (the router checks it
too, 9.1) and applies the row-level rule: a Referrer reaches only Threads whose
``referrer_account_id`` is their own (their Account, or a Referral_Job they
posted); HL_Admins reach every Thread. For a Referrer a missing, foreign or
HL-posted Job and a missing or foreign Thread all raise the same NotFound (6.7,
8.7, 9.13). The order of checks is Role, then (for a Referrer's write) the
Approval_State, then the object lookup, then the request body (6.9, 20.14).

A post locks the thread row and takes ``message_count + 1`` as its position (7.9).
Each write appends its Thread_Event in the same transaction, so both commit or
neither does (13.1, 13.2, 13.4). Nothing here writes the Job_Status_History or
calls candidate-service (13.7, 19.4). Reads never write (8.9).
"""

import logging
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.identity import IdentityClient, IdentityUnavailableError, ReferrerNotFoundError
from app.core.clock import Clock, utcnow
from app.models.enums import JobSource
from app.models.job import Job
from app.models.referrer_thread import (
    LABEL_HL,
    LABEL_REFERRER,
    AnchorType,
    ReferrerThread,
    ReferrerThreadEvent,
    ReferrerThreadMessage,
    ThreadEventType,
)
from app.schemas.referrer_thread import (
    MessageIn,
    ThreadStartIn,
    participant_fields,
    referrer_forbidden_targets,
)
from app.services.errors import (
    DependencyUnavailable,
    Forbidden,
    NotFound,
    ThreadReferrerNotApproved,
    ThreadWriteFailed,
    ValidationFailed,
)
from app.services.session import ApprovalState, Role, Session
from app.services.thread_cursor import (
    check_page_size,
    decode_cursor,
    decode_page_token,
    encode_cursor,
    encode_page_token,
    parse_input,
)

logger = logging.getLogger(__name__)

_LABELS = {Role.HL_ADMIN: LABEL_HL, Role.REFERRER: LABEL_REFERRER}


@dataclass(frozen=True)
class MessageCommitted:
    """A committed Message: identifiers only, the input to notification dispatch (14.8)."""

    thread_id: uuid.UUID
    message_id: uuid.UUID
    referrer_account_id: uuid.UUID
    author_account_id: uuid.UUID
    author_label: str


AfterCommit = Callable[[MessageCommitted], Awaitable[None]]


@dataclass(frozen=True)
class StartResult:
    thread: ReferrerThread
    message: ReferrerThreadMessage


@dataclass(frozen=True)
class ThreadPage:
    threads: Sequence[ReferrerThread]
    next_page_token: str | None


@dataclass(frozen=True)
class MessagePage:
    thread: ReferrerThread
    messages: Sequence[ReferrerThreadMessage]
    cursor: str | None
    next_cursor: str | None


@dataclass(frozen=True)
class EventPage:
    events: Sequence[ReferrerThreadEvent]
    next_page_token: str | None


def _label_for(session: Session) -> str:
    label = _LABELS.get(session.role)
    if label is None:
        # A Candidate is never a Referrer_Thread participant (9.2, 10.6).
        raise Forbidden()
    return label


def _require_admin(session: Session) -> None:
    if session.role is not Role.HL_ADMIN:
        raise Forbidden()


def _require_referrer(session: Session) -> None:
    if session.role is not Role.REFERRER:
        raise Forbidden()


def _check_body(session: Session, payload: object) -> None:
    """Participant fields are a validation error (9.9); a Referrer naming a target is
    forbidden (9.8)."""
    if not isinstance(payload, dict):
        return
    if session.role is Role.REFERRER and referrer_forbidden_targets(payload):
        raise Forbidden()
    named = participant_fields(payload)
    if named:
        raise ValidationFailed(named, "Participants and visibility cannot be chosen.")


class ReferrerThreadService:
    def __init__(
        self,
        db: AsyncSession,
        identity: IdentityClient,
        clock: Clock = utcnow,
        *,
        after_commit: AfterCommit | None = None,
    ) -> None:
        self._db = db
        self._identity = identity
        self._clock = clock
        self._after_commit = after_commit

    # Access.

    async def _require_approved(self, session: Session) -> None:
        """The referrers-and-jobs standing check: only ``Approved`` may write (6.9, 7.6)."""
        try:
            standing = await self._identity.get_standing(session.account_id)
        except ReferrerNotFoundError as exc:
            raise ThreadReferrerNotApproved() from exc
        except IdentityUnavailableError as exc:
            raise DependencyUnavailable() from exc
        if standing.approval_state is not ApprovalState.APPROVED:
            raise ThreadReferrerNotApproved()

    async def _require_referrer_account(self, account_id: uuid.UUID) -> None:
        """An HL_Admin's target must be a Referrer account identity-service knows (6.8)."""
        try:
            await self._identity.get_standing(account_id)
        except ReferrerNotFoundError as exc:
            raise NotFound() from exc
        except IdentityUnavailableError as exc:
            raise DependencyUnavailable() from exc

    async def _job_for(self, session: Session, job_id: uuid.UUID) -> Job:
        """A Referrer's own Referral_Job, or for HL any Referral_Job.

        A Referrer gets one NotFound for missing, foreign and HL-posted jobs (6.7);
        HL gets NotFound for a missing job and a validation error for an
        HL-posted one (6.5, 6.6, 8.11).
        """
        job = await self._db.get(Job, job_id)
        if session.role is Role.REFERRER:
            if job is None or job.source is not JobSource.REFERRAL:
                raise NotFound()
            if job.posted_by != session.account_id:
                raise NotFound()
            return job
        if job is None:
            raise NotFound()
        if job.source is not JobSource.REFERRAL:
            raise ValidationFailed(["job_id"], "The job has no referrer.")
        return job

    async def _thread_for(
        self, session: Session, thread_id: uuid.UUID, *, lock: bool = False
    ) -> ReferrerThread:
        query = select(ReferrerThread).where(ReferrerThread.id == thread_id)
        if session.role is Role.REFERRER:
            query = query.where(ReferrerThread.referrer_account_id == session.account_id)
        if lock:
            query = query.with_for_update()
        thread = await self._db.scalar(query)
        if thread is None:
            raise NotFound()
        return thread

    # Writes.

    async def start_for_account(
        self, *, session: Session, account_id: uuid.UUID | None, payload: object
    ) -> StartResult:
        """An account-attached Thread: a Referrer's own (account_id None) or HL's for
        a named Referrer (6.3, 6.4)."""
        label = _label_for(session)
        if session.role is Role.REFERRER:
            if account_id is not None:
                raise Forbidden()
            await self._require_approved(session)
            owner = session.account_id
        else:
            if account_id is None:
                raise Forbidden()
            await self._require_referrer_account(account_id)
            owner = account_id
        return await self._create(
            session=session,
            label=label,
            anchor=AnchorType.REFERRER_ACCOUNT,
            job_id=None,
            owner=owner,
            payload=payload,
        )

    async def start_for_job(
        self, *, session: Session, job_id: uuid.UUID, payload: object
    ) -> StartResult:
        """A Thread on a Referral_Job, in any Job_Status (6.1, 6.2, 6.13)."""
        label = _label_for(session)
        if session.role is Role.REFERRER:
            await self._require_approved(session)
        job = await self._job_for(session, job_id)
        return await self._create(
            session=session,
            label=label,
            anchor=AnchorType.REFERRAL_JOB,
            job_id=job.id,
            owner=job.posted_by,
            payload=payload,
        )

    async def _create(
        self,
        *,
        session: Session,
        label: str,
        anchor: AnchorType,
        job_id: uuid.UUID | None,
        owner: uuid.UUID,
        payload: object,
    ) -> StartResult:
        try:
            _check_body(session, payload)
            data = parse_input(ThreadStartIn, payload)
            existing = await self._find_started(session, anchor, job_id, owner, data.post_key)
            if existing is not None:
                await self._db.commit()
                return existing
            now = self._clock()
            thread = ReferrerThread(
                id=uuid.uuid4(),
                anchor_type=anchor,
                referral_job_id=job_id,
                referrer_account_id=owner,
                subject=data.subject,
                created_by_account_id=session.account_id,
                created_by_label=label,
                created_at=now,
                last_message_at=now,
                message_count=1,
            )
            message = ReferrerThreadMessage(
                id=uuid.uuid4(),
                thread_id=thread.id,
                position=1,
                author_account_id=session.account_id,
                author_label=label,
                body=data.body,
                post_key=data.post_key,
                created_at=now,
            )
            self._db.add(thread)
            await self._db.flush()
            self._db.add(message)
            self._db.add(self._event(thread, message, ThreadEventType.THREAD_STARTED))
            await self._db.flush()
        except Exception:
            await self._db.rollback()
            raise
        await self._commit()
        await self._notify(thread, message)
        return StartResult(thread=thread, message=message)

    async def _find_started(
        self,
        session: Session,
        anchor: AnchorType,
        job_id: uuid.UUID | None,
        owner: uuid.UUID,
        post_key: str,
    ) -> StartResult | None:
        """A resubmitted start (same author, anchor and Post_Key) resolves to its Thread."""
        query = (
            select(ReferrerThread, ReferrerThreadMessage)
            .join(ReferrerThreadMessage, ReferrerThreadMessage.thread_id == ReferrerThread.id)
            .where(
                ReferrerThread.anchor_type == anchor,
                ReferrerThread.referrer_account_id == owner,
                ReferrerThreadMessage.position == 1,
                ReferrerThreadMessage.author_account_id == session.account_id,
                ReferrerThreadMessage.post_key == post_key,
            )
        )
        if job_id is not None:
            query = query.where(ReferrerThread.referral_job_id == job_id)
        row = (await self._db.execute(query)).first()
        return None if row is None else StartResult(thread=row[0], message=row[1])

    async def post(
        self, *, session: Session, thread_id: uuid.UUID, payload: object
    ) -> ReferrerThreadMessage:
        """Append one Message, or return the original for a repeated Post_Key (7.1, 7.2, 7.7)."""
        label = _label_for(session)
        if session.role is Role.REFERRER:
            await self._require_approved(session)
        try:
            thread = await self._thread_for(session, thread_id, lock=True)
            _check_body(session, payload)
            data = parse_input(MessageIn, payload)
            existing = await self._db.scalar(
                select(ReferrerThreadMessage).where(
                    ReferrerThreadMessage.thread_id == thread.id,
                    ReferrerThreadMessage.author_account_id == session.account_id,
                    ReferrerThreadMessage.post_key == data.post_key,
                )
            )
            if existing is not None:
                # No second Message, Thread_Event or notification (7.7, 13.10).
                await self._db.commit()
                return existing
            now = max(self._clock(), thread.last_message_at)
            message = ReferrerThreadMessage(
                id=uuid.uuid4(),
                thread_id=thread.id,
                position=thread.message_count + 1,
                author_account_id=session.account_id,
                author_label=label,
                body=data.body,
                post_key=data.post_key,
                created_at=now,
            )
            self._db.add(message)
            thread.message_count += 1
            thread.last_message_at = now
            self._db.add(self._event(thread, message, ThreadEventType.THREAD_MESSAGE_POSTED))
            await self._db.flush()
        except Exception:
            await self._db.rollback()
            raise
        await self._commit()
        await self._notify(thread, message)
        return message

    @staticmethod
    def _event(
        thread: ReferrerThread, message: ReferrerThreadMessage, event_type: ThreadEventType
    ) -> ReferrerThreadEvent:
        """Thread id, label, actor and the Message's timestamp; no body, no subject (13.3)."""
        return ReferrerThreadEvent(
            id=uuid.uuid4(),
            thread_id=thread.id,
            event_type=event_type,
            actor_account_id=message.author_account_id,
            author_label=message.author_label,
            created_at=message.created_at,
        )

    async def _commit(self) -> None:
        try:
            await self._db.commit()
        except SQLAlchemyError as exc:
            await self._db.rollback()
            raise ThreadWriteFailed() from exc

    async def _notify(self, thread: ReferrerThread, message: ReferrerThreadMessage) -> None:
        """Post-commit only (14.8); a failure never reaches the author (14.10)."""
        if self._after_commit is None:
            return
        try:
            await self._after_commit(
                MessageCommitted(
                    thread_id=thread.id,
                    message_id=message.id,
                    referrer_account_id=thread.referrer_account_id,
                    author_account_id=message.author_account_id,
                    author_label=message.author_label,
                )
            )
        except Exception:
            logger.exception("thread notification dispatch failed for message %s", message.id)

    # Reads (allowed for a non-approved Referrer, 8.8).

    async def list_own(
        self, *, session: Session, page_size: int | None = None, page_token: str | None = None
    ) -> ThreadPage:
        """Every Thread on the Referrer's Account and on the jobs they posted (8.2)."""
        _require_referrer(session)
        query = select(ReferrerThread).where(
            ReferrerThread.referrer_account_id == session.account_id
        )
        return await self._page(query, f"own:{session.account_id}", page_size, page_token)

    async def list_for_job(
        self,
        *,
        session: Session,
        job_id: uuid.UUID,
        page_size: int | None = None,
        page_token: str | None = None,
    ) -> ThreadPage:
        _label_for(session)
        job = await self._job_for(session, job_id)
        query = select(ReferrerThread).where(ReferrerThread.referral_job_id == job.id)
        return await self._page(query, f"job:{job.id}", page_size, page_token)

    async def list_for_account(
        self,
        *,
        session: Session,
        account_id: uuid.UUID,
        page_size: int | None = None,
        page_token: str | None = None,
    ) -> ThreadPage:
        """HL: the account-attached Threads of one Referrer (8.1, 8.10)."""
        _require_admin(session)
        await self._require_referrer_account(account_id)
        query = select(ReferrerThread).where(
            ReferrerThread.anchor_type == AnchorType.REFERRER_ACCOUNT,
            ReferrerThread.referrer_account_id == account_id,
        )
        return await self._page(query, f"account:{account_id}", page_size, page_token)

    async def _page(
        self, query: Any, scope: str, page_size: int | None, page_token: str | None
    ) -> ThreadPage:
        size = check_page_size(page_size)
        if page_token is not None:
            raw_at, raw_id = decode_page_token(page_token, scope=scope, parts=2)
            try:
                at, last_id = datetime.fromisoformat(raw_at), uuid.UUID(raw_id)
            except ValueError as exc:
                raise ValidationFailed(["page_token"], "The page token is invalid.") from exc
            query = query.where(
                or_(
                    ReferrerThread.last_message_at < at,
                    and_(ReferrerThread.last_message_at == at, ReferrerThread.id > last_id),
                )
            )
        rows = (
            await self._db.scalars(
                query.order_by(ReferrerThread.last_message_at.desc(), ReferrerThread.id).limit(
                    size + 1
                )
            )
        ).all()
        threads = rows[:size]
        token = (
            encode_page_token(scope, threads[-1].last_message_at.isoformat(), str(threads[-1].id))
            if len(rows) > size
            else None
        )
        return ThreadPage(threads=threads, next_page_token=token)

    async def read(
        self,
        *,
        session: Session,
        thread_id: uuid.UUID,
        cursor: str | None = None,
        page_size: int | None = None,
    ) -> MessagePage:
        """One page of Messages in position order, after ``cursor`` when given (8.3, 8.4)."""
        _label_for(session)
        thread = await self._thread_for(session, thread_id)
        size = check_page_size(page_size)
        after = (
            0
            if cursor is None
            else decode_cursor(cursor, thread_id=thread.id, message_count=thread.message_count)
        )
        rows = (
            await self._db.scalars(
                select(ReferrerThreadMessage)
                .where(
                    ReferrerThreadMessage.thread_id == thread.id,
                    ReferrerThreadMessage.position > after,
                )
                .order_by(ReferrerThreadMessage.position)
                .limit(size + 1)
            )
        ).all()
        messages = rows[:size]
        page_cursor = encode_cursor(thread.id, messages[-1].position) if messages else cursor
        return MessagePage(
            thread=thread,
            messages=messages,
            cursor=page_cursor,
            next_cursor=page_cursor if len(rows) > size else None,
        )

    async def events(
        self,
        *,
        session: Session,
        thread_id: uuid.UUID,
        page_size: int | None = None,
        page_token: str | None = None,
    ) -> EventPage:
        """HL only; ascending timestamp, append order as tie-break (13.5, 13.6)."""
        _require_admin(session)
        thread = await self._thread_for(session, thread_id)
        size = check_page_size(page_size)
        query = select(ReferrerThreadEvent).where(ReferrerThreadEvent.thread_id == thread.id)
        scope = f"events:{thread.id}"
        if page_token is not None:
            raw_at, raw_seq = decode_page_token(page_token, scope=scope, parts=2)
            try:
                at, seq = datetime.fromisoformat(raw_at), int(raw_seq)
            except ValueError as exc:
                raise ValidationFailed(["page_token"], "The page token is invalid.") from exc
            query = query.where(
                or_(
                    ReferrerThreadEvent.created_at > at,
                    and_(ReferrerThreadEvent.created_at == at, ReferrerThreadEvent.seq > seq),
                )
            )
        rows = (
            await self._db.scalars(
                query.order_by(ReferrerThreadEvent.created_at, ReferrerThreadEvent.seq).limit(
                    size + 1
                )
            )
        ).all()
        events = rows[:size]
        token = (
            encode_page_token(scope, events[-1].created_at.isoformat(), str(events[-1].seq))
            if len(rows) > size
            else None
        )
        return EventPage(events=events, next_page_token=token)
