"""Referrer_Thread notification policy and batching (threads Requirements 14 to 16).

job-service's own implementation (15.14, assumption A1): nothing is shared with
candidate-service and neither calls the other.

Recipients (14.3 to 14.6): an HL_Admin's Message notifies only the Referrer who
owns the Thread; a Referrer's Message notifies every Active HL_Admin. The author
is never a recipient, and an HL Message never notifies other admins.

Batching, per (Thread, recipient), on durable state (15.1 to 15.5, 15.9):

- A committed Message for a recipient with no open Notification_Window opens one
  with ``INSERT ... ON CONFLICT DO NOTHING``. The insert is the claim: only the
  Message that inserted the row sends the Immediate_Notification, so two
  simultaneous first Messages send one (15.15).
- Otherwise the Message is collected (a pending row) and no email is sent (15.2).
- ``dispatch_due`` claims windows whose end has passed with ``FOR UPDATE SKIP
  LOCKED``. A window with collected Messages marks them reported, opens the next
  window and commits *before* its one Digest_Notification is sent, so a digest is
  sent at most once even with several instances (15.3, 15.12); a window with
  nothing collected is deleted silently (15.4).

Every window boundary comes from the injectable clock (15.8). Nothing here raises
into the author's request: the Message has already committed (14.10). No body is
ever read; the subject is held in memory only for the email (16.12).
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

from app.clients.identity import IdentityContactClient, IdentityUnavailableError
from app.core.clock import Clock, utcnow
from app.models.referrer_thread import LABEL_HL, ReferrerThread
from app.models.thread_notification import (
    RECIPIENT_ADMIN,
    RECIPIENT_REFERRER,
    ReferrerThreadNotificationPending,
    ReferrerThreadNotificationState,
)
from app.services.referrer_threads import MessageCommitted

logger = logging.getLogger(__name__)

# Frontend routes a Thread_Link points at (threads 24.10).
REFERRER_THREAD_PATH = "/referrer/threads/{thread_id}"
ADMIN_THREAD_PATH = "/admin/referrer-threads/{thread_id}"


class EmailKind(enum.StrEnum):
    IMMEDIATE = "immediate"
    DIGEST = "digest"


@dataclass(frozen=True)
class ThreadEmail:
    """One thread notification to one recipient. Never a Message body (16.3, 16.4)."""

    kind: EmailKind
    thread_id: uuid.UUID
    recipient_account_id: uuid.UUID
    recipient_role: str
    subject: str
    link: str
    idempotency_key: str
    # Immediate only: the author's Author_Label (16.3).
    author_label: str | None = None
    # Digest only: the number of collected Messages, 1 or more (16.4).
    message_count: int | None = None


class ThreadNotifier(Protocol):
    async def send(self, email: ThreadEmail) -> None:
        """Deliver one notification; never raises (14.10)."""
        ...


class LoggingThreadNotifier:
    """Logs ids only (no subject), so local development needs no email provider."""

    async def send(self, email: ThreadEmail) -> None:
        logger.info(
            "thread %s notification for %s %s (thread %s)",
            email.kind.value,
            email.recipient_role,
            email.recipient_account_id,
            email.thread_id,
        )


def thread_link(base_url: str, role: str, thread_id: uuid.UUID) -> str:
    path = REFERRER_THREAD_PATH if role == RECIPIENT_REFERRER else ADMIN_THREAD_PATH
    return base_url.rstrip("/") + path.format(thread_id=thread_id)


def notification_key(
    thread_id: uuid.UUID, recipient: uuid.UUID, message_ids: Sequence[uuid.UUID]
) -> str:
    """Derived from the thread, the recipient and the reported Messages (16.6)."""
    digest = hashlib.sha256(",".join(sorted(str(m) for m in message_ids)).encode()).hexdigest()
    return f"rthread:{thread_id}:{recipient}:{digest[:32]}"


@dataclass(frozen=True)
class Recipient:
    account_id: uuid.UUID
    role: str


class ThreadNotificationPolicy:
    def __init__(
        self,
        *,
        sessionmaker: async_sessionmaker[AsyncSession],
        identity: IdentityContactClient,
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
        """Who must hear about ``event`` (14.3 to 14.6, 14.12)."""
        if event.author_label == LABEL_HL:
            owner = event.referrer_account_id
            if owner == event.author_account_id:
                return []
            return [Recipient(owner, RECIPIENT_REFERRER)]
        try:
            admins = await self._identity.list_hl_recipients()
        except IdentityUnavailableError:
            # No recipient can be resolved: nothing is sent and the post still succeeds.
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
            recipients = await self.recipients(event)
            for recipient in recipients:
                await self._for_recipient(event, recipient)
        except Exception:
            logger.exception("thread notification failed for message %s", event.message_id)

    async def _for_recipient(self, event: MessageCommitted, recipient: Recipient) -> None:
        now = self._clock()
        async with self._sessionmaker() as db:
            opened = await db.scalar(
                insert(ReferrerThreadNotificationState)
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
                .returning(ReferrerThreadNotificationState.id)
            )
            if opened is None:
                # A window is open: collect this Message, send nothing now (15.2).
                state = await db.scalar(
                    select(ReferrerThreadNotificationState)
                    .where(
                        ReferrerThreadNotificationState.thread_id == event.thread_id,
                        ReferrerThreadNotificationState.recipient_account_id
                        == recipient.account_id,
                    )
                    .with_for_update()
                )
                if state is None:
                    # The window closed between the insert and the read: try again.
                    await db.rollback()
                    await self._for_recipient(event, recipient)
                    return
                db.add(
                    ReferrerThreadNotificationPending(
                        state_id=state.id, message_id=event.message_id
                    )
                )
                state.collected_count += 1
                state.updated_at = now
                await db.commit()
                return
            subject = await db.scalar(
                select(ReferrerThread.subject).where(ReferrerThread.id == event.thread_id)
            )
            await db.commit()
        if subject is None:
            return
        await self._send(
            ThreadEmail(
                kind=EmailKind.IMMEDIATE,
                thread_id=event.thread_id,
                recipient_account_id=recipient.account_id,
                recipient_role=recipient.role,
                subject=subject,
                link=thread_link(self._link_base_url, recipient.role, event.thread_id),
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
                    select(ReferrerThreadNotificationState)
                    .where(ReferrerThreadNotificationState.window_ends_at <= now)
                    .order_by(ReferrerThreadNotificationState.window_ends_at)
                    .limit(self._batch_size)
                    .with_for_update(skip_locked=True)
                )
            ).all()
            for state in states:
                pending = (
                    await db.scalars(
                        select(ReferrerThreadNotificationPending.message_id).where(
                            ReferrerThreadNotificationPending.state_id == state.id,
                            ReferrerThreadNotificationPending.reported.is_(False),
                        )
                    )
                ).all()
                if not pending:
                    # Closed silently; the next Message is Immediate again (15.4).
                    await db.execute(
                        delete(ReferrerThreadNotificationState).where(
                            ReferrerThreadNotificationState.id == state.id
                        )
                    )
                    continue
                subject = await db.scalar(
                    select(ReferrerThread.subject).where(ReferrerThread.id == state.thread_id)
                )
                # Reported whatever the delivery outcome; the next window opens now (15.3, 15.17).
                await db.execute(
                    update(ReferrerThreadNotificationPending)
                    .where(
                        ReferrerThreadNotificationPending.state_id == state.id,
                        ReferrerThreadNotificationPending.message_id.in_(pending),
                    )
                    .values(reported=True)
                )
                state.collected_count = 0
                state.window_started_at = now
                state.window_ends_at = now + self._window
                state.updated_at = now
                if subject is None:
                    continue
                emails.append(
                    ThreadEmail(
                        kind=EmailKind.DIGEST,
                        thread_id=state.thread_id,
                        recipient_account_id=state.recipient_account_id,
                        recipient_role=state.recipient_role,
                        subject=subject,
                        link=thread_link(
                            self._link_base_url, state.recipient_role, state.thread_id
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
