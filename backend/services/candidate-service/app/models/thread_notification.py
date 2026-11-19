"""Durable Notification_State for Candidate_Thread email batching (threads Requirement 15).

One row per (Thread, Notification_Recipient) exists only while that recipient has
an open Notification_Window; a window that ends empty deletes its row, so the
next Message is Immediate again (15.4). The unique key makes opening a window an
atomic claim: of two simultaneous first Messages exactly one inserts the row and
sends the Immediate_Notification, the other is collected (15.15). Messages
collected during a window are rows of ``ThreadNotificationPendingMessage``; a
Digest_Notification marks them reported (15.3). Both tables cascade from the
thread, so Erasure removes them with it (15.16).
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

# Who the recipient is, which decides the Thread_Link route and Template wording.
RECIPIENT_CANDIDATE = "candidate"
RECIPIENT_ADMIN = "admin"


class ThreadNotificationState(Base):
    __tablename__ = "candidate_thread_notification_state"
    __table_args__ = (
        UniqueConstraint(
            "thread_id", "recipient_account_id", name="uq_candidate_thread_notification_recipient"
        ),
        CheckConstraint(
            "recipient_role IN ('candidate', 'admin')",
            name="ck_candidate_thread_notification_role",
        ),
        CheckConstraint("collected_count >= 0", name="ck_candidate_thread_notification_collected"),
        # The dispatcher's claim query: windows whose end has passed (15.11).
        Index("ix_candidate_thread_notification_window_ends", "window_ends_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    thread_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("candidate_thread.id", ondelete="CASCADE")
    )
    recipient_account_id: Mapped[str] = mapped_column(String(64))
    recipient_role: Mapped[str] = mapped_column(String(16))
    window_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    window_ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Messages collected in the open window and not yet reported.
    collected_count: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ThreadNotificationPendingMessage(Base):
    __tablename__ = "candidate_thread_notification_pending"

    state_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("candidate_thread_notification_state.id", ondelete="CASCADE"),
        primary_key=True,
    )
    message_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("candidate_thread_message.id", ondelete="CASCADE"), primary_key=True
    )
    # Set when a Digest_Notification reported this Message, whatever its Delivery_State.
    reported: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
