"""Durable Notification_State for Referrer_Thread email batching (threads Requirement 15).

job-service's own copy of the batching state (15.14); nothing is shared with
candidate-service. One row per (Thread, Notification_Recipient) exists only while
that recipient's Notification_Window is open; a window that ends empty deletes its
row (15.4). The unique key makes opening a window an atomic claim, so two
simultaneous first Messages send one Immediate_Notification (15.15). Collected
Messages are ``ReferrerThreadNotificationPending`` rows, marked reported by the
Digest_Notification that reports them (15.3).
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

RECIPIENT_REFERRER = "referrer"
RECIPIENT_ADMIN = "admin"


class ReferrerThreadNotificationState(Base):
    __tablename__ = "referrer_thread_notification_state"
    __table_args__ = (
        UniqueConstraint(
            "thread_id", "recipient_account_id", name="uq_referrer_thread_notification_recipient"
        ),
        CheckConstraint(
            "recipient_role IN ('referrer', 'admin')", name="ck_referrer_thread_notification_role"
        ),
        CheckConstraint("collected_count >= 0", name="ck_referrer_thread_notification_collected"),
        Index("ix_referrer_thread_notification_window_ends", "window_ends_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    thread_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("referrer_thread.id", ondelete="CASCADE")
    )
    recipient_account_id: Mapped[uuid.UUID] = mapped_column()
    recipient_role: Mapped[str] = mapped_column(String(16))
    window_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    window_ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    collected_count: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ReferrerThreadNotificationPending(Base):
    __tablename__ = "referrer_thread_notification_pending"

    state_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("referrer_thread_notification_state.id", ondelete="CASCADE"),
        primary_key=True,
    )
    message_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("referrer_thread_message.id", ondelete="CASCADE"), primary_key=True
    )
    reported: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
