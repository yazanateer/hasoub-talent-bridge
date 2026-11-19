"""Candidate_Thread notification policy and batching (threads Requirements 14 to 16).

candidate-service's own implementation (15.14, assumption A1): job-service keeps
its own, and neither calls the other.

Recipients (14.1, 14.2, 14.5, 14.6): an HL_Admin's Message notifies only the
Candidate linked to the Thread's Candidate_Record; a Candidate's Message notifies
every Active HL_Admin. The author is never a recipient, and an HL Message never
notifies other admins. An erased record notifies nobody (14.13, 18.3).

Batching, per (Thread, recipient), on durable state (15.1 to 15.5, 15.9):

- A committed Message for a recipient with no open Notification_Window opens one
  with ``INSERT ... ON CONFLICT DO NOTHING``; only the Message whose insert won
  sends the Immediate_Notification, so simultaneous first Messages send one (15.15).
- Otherwise the Message is collected as a pending row and nothing is sent (15.2).
- ``dispatch_due`` claims windows whose end has passed with ``FOR UPDATE SKIP
  LOCKED``: collected Messages are marked reported and the next window opens, all
  committed before the single Digest_Notification is sent (15.3, 15.12); an empty
  window is deleted silently (15.4).

Window boundaries come from the injectable clock (15.8). Nothing raises into the
author's request (14.10). No body is read; the subject is held in memory only to
render the email (16.12).
"""

import enum
import hashlib
import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Protocol

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.clients.identity import IdentityHlRecipientsClient, IdentityUnavailableError
from app.core.clock import Clock, utcnow
from app.models.candidate_record import CandidateRecord
from app.models.candidate_thread import LABEL_HL, CandidateThread
from app.models.thread_notification import (
    RECIPIENT_ADMIN,
    RECIPIENT_CANDIDATE,
    ThreadNotificationPendingMessage,
    ThreadNotificationState,
)
from app.services.threads import MessageCommitted

logger = logging.getLogger(__name__)

# Frontend routes a Thread_Link points at (threads 24.10).
CANDIDATE_THREAD_PATH = "/candidate/threads/{thread_id}"
ADMIN_THREAD_PATH = "/admin/candidates/{record_id}/threads/{thread_id}"


class EmailKind(enum.StrEnum):
    IMMEDIATE = "immediate"
    DIGEST = "digest"


@dataclass(frozen=True)
class ThreadEmail:
    """One thread notification to one recipient. Never a Message body (16.3, 16.4)."""

    kind: EmailKind
    thread_id: uuid.UUID
    recipient_account_id: str
    recipient_role: str
    subject: str
    link: str
    idempotency_key: str
    author_label: str | None = None
    message_count: int | None = None


class ThreadNotifier(Protocol):
    async def send(self, email: ThreadEmail) -> None:
        """Deliver one notification; never raises (14.10)."""
        ...


class LoggingThreadNotifier:
    """NOTIFIER=logging: logs ids only (no subject); no email provider needed."""

    async def send(self, email: ThreadEmail) -> None:
        logger.info(
            "thread %s notification for %s %s (thread %s)",
            email.kind.value,
            email.recipient_role,
            email.recipient_account_id,
            email.thread_id,
        )


def thread_link(base_url: str, role: str, record_id: uuid.UUID, thread_id: uuid.UUID) -> str:
    path = (
        CANDIDATE_THREAD_PATH.format(thread_id=thread_id)
        if role == RECIPIENT_CANDIDATE
        else ADMIN_THREAD_PATH.format(record_id=record_id, thread_id=thread_id)
    )
    return base_url.rstrip("/") + path


def notification_key(thread_id: uuid.UUID, recipient: str, message_ids: Sequence[uuid.UUID]) -> str:
    """Derived from the thread, the recipient and the reported Messages (16.6)."""
    digest = hashlib.sha256(",".join(sorted(str(m) for m in message_ids)).encode()).hexdigest()
    return f"cthread:{thread_id}:{recipient}:{digest[:32]}"


@dataclass(frozen=True)
class Recipient:
    account_id: str
    role: str


class ThreadNotificationPolicy:
    def __init__(
        self,
        *,
        sessionmaker: async_sessionmaker[AsyncSession],
        identity: IdentityHlRecipientsClient,
        notifier: ThreadNotifier,
        window: timedelta,
        link_base_url: str,
        clock: Clock = utcnow,
        batch_size: int = 100,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._identity = identity
        self._notifier = notifier
        self._window = window
        self._link_base_url = link_base_url
        self._clock = clock
        self._batch_size = batch_size

    async def recipients(self, event: MessageCommitted) -> list[Recipient]:
        """Who must hear about ``event`` (14.1, 14.2, 14.5, 14.6, 14.12, 14.13)."""
        if event.author_label == LABEL_HL:
            async with self._sessionmaker() as db:
                account = await db.scalar(
                    select(CandidateRecord.account_identifier).where(
                        CandidateRecord.id == event.record_id,
                        CandidateRecord.erased_at.is_(None),
                    )
                )
            if account is None or account == event.author_account_id:
                return []
            return [Recipient(account, RECIPIENT_CANDIDATE)]
        try:
            admins = await self._identity.list_hl_recipients()
        except IdentityUnavailableError:
            logger.warning("HL recipients unavailable for thread %s", event.thread_id)
            return []
        return [
            Recipient(admin.account_id, RECIPIENT_ADMIN)
            for admin in admins
            if admin.account_id != event.author_account_id
        ]

    async def on_message(self, event: MessageCommitted) -> None:
        """Called after the Message committed (14.8); never raises (14.10)."""
        try:
            for recipient in await self.recipients(event):
                await self._for_recipient(event, recipient)
        except Exception:
            logger.exception("thread notification failed for message %s", event.message_id)

    async def _for_recipient(self, event: MessageCommitted, recipient: Recipient) -> None:
        now = self._clock()
        async with self._sessionmaker() as db:
            thread = await db.scalar(
                select(CandidateThread).where(CandidateThread.id == event.thread_id)
            )
            if thread is None:
                return  # erased since the post committed: nothing is sent (18.3)
            opened = await db.scalar(
                insert(ThreadNotificationState)
                .values(
                    id=uuid.uuid4(),
                    thread_id=event.thread_id,
                    recipient_account_id=recipient.account_id,
                    recipient_role=recipient.role,
                    window_started_at=now,
                    window_ends_at=now + self._window,
                    collected_count=0,
                    updated_at=now,
                )
                .on_conflict_do_nothing(index_elements=["thread_id", "recipient_account_id"])
                .returning(ThreadNotificationState.id)
            )
            if opened is None:
                state = await db.scalar(
                    select(ThreadNotificationState)
                    .where(
                        ThreadNotificationState.thread_id == event.thread_id,
                        ThreadNotificationState.recipient_account_id == recipient.account_id,
                    )
                    .with_for_update()
                )
                if state is None:
                    await db.rollback()
                    await self._for_recipient(event, recipient)
                    return
                db.add(
                    ThreadNotificationPendingMessage(state_id=state.id, message_id=event.message_id)
                )
                state.collected_count += 1
                state.updated_at = now
                await db.commit()
                return
            subject = thread.subject
            await db.commit()
        await self._send(
            ThreadEmail(
                kind=EmailKind.IMMEDIATE,
                thread_id=event.thread_id,
                recipient_account_id=recipient.account_id,
                recipient_role=recipient.role,
                subject=subject,
                link=thread_link(
                    self._link_base_url, recipient.role, event.record_id, event.thread_id
                ),
                idempotency_key=notification_key(
                    event.thread_id, recipient.account_id, [event.message_id]
                ),
                author_label=event.author_label,
            )
        )

    async def dispatch_due(self) -> int:
        """Send every due Digest_Notification once and close empty windows (15.3, 15.4,
        15.10 to 15.12). Returns the number of digests sent; never raises."""
        try:
            emails = await self._claim_due()
        except Exception:
            logger.exception("claiming due thread notification windows failed")
            return 0
        for email in emails:
            await self._send(email)
        return len(emails)

    async def _claim_due(self) -> list[ThreadEmail]:
        now = self._clock()
        emails: list[ThreadEmail] = []
        async with self._sessionmaker() as db:
            states = (
                await db.scalars(
                    select(ThreadNotificationState)
                    .where(ThreadNotificationState.window_ends_at <= now)
                    .order_by(ThreadNotificationState.window_ends_at)
                    .limit(self._batch_size)
                    .with_for_update(skip_locked=True)
                )
            ).all()
            for state in states:
                pending = (
                    await db.scalars(
                        select(ThreadNotificationPendingMessage.message_id).where(
                            ThreadNotificationPendingMessage.state_id == state.id,
                            ThreadNotificationPendingMessage.reported.is_(False),
                        )
                    )
                ).all()
                if not pending:
                    await db.execute(
                        delete(ThreadNotificationState).where(
                            ThreadNotificationState.id == state.id
                        )
                    )
                    continue
                thread = await db.get(CandidateThread, state.thread_id)
                await db.execute(
                    update(ThreadNotificationPendingMessage)
                    .where(
                        ThreadNotificationPendingMessage.state_id == state.id,
                        ThreadNotificationPendingMessage.message_id.in_(pending),
                    )
                    .values(reported=True)
                )
                state.collected_count = 0
                state.window_started_at = now
                state.window_ends_at = now + self._window
                state.updated_at = now
                if thread is None:
                    continue
                emails.append(
                    ThreadEmail(
                        kind=EmailKind.DIGEST,
                        thread_id=state.thread_id,
                        recipient_account_id=state.recipient_account_id,
                        recipient_role=state.recipient_role,
                        subject=thread.subject,
                        link=thread_link(
                            self._link_base_url,
                            state.recipient_role,
                            thread.candidate_record_id,
                            state.thread_id,
                        ),
                        idempotency_key=notification_key(
                            state.thread_id, state.recipient_account_id, pending
                        ),
                        message_count=len(pending),
                    )
                )
            # Committed before any send: a crash loses a digest, never duplicates it.
            await db.commit()
        return emails

    async def _send(self, email: ThreadEmail) -> None:
        try:
            await self._notifier.send(email)
        except Exception:
            logger.exception("thread %s notification failed", email.kind.value)
