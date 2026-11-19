"""Referrer_Threads, their Messages and the Thread_Event log (threads Requirements 6, 7, 13).

A Referrer_Thread is attached to a Referral_Job or to a Referrer Account, fixed at
creation. ``referrer_account_id`` is always the owning Referrer: the job's
``posted_by`` for a job-attached thread, the Account itself otherwise. Account ids
are opaque identity-service ids with no cross-service foreign key. Messages and
Thread_Events are append-only; the listeners below reject any ORM update or delete.
"""

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    event,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import sql_in, string_enum


class AnchorType(enum.StrEnum):
    REFERRAL_JOB = "referral_job"
    REFERRER_ACCOUNT = "referrer_account"


class ThreadEventType(enum.StrEnum):
    THREAD_STARTED = "Thread_Started"
    THREAD_MESSAGE_POSTED = "Thread_Message_Posted"


# Author_Label values on a Referrer_Thread (Requirement 10.1).
LABEL_HL = "HL"
LABEL_REFERRER = "Referrer"
_LABEL_CHECK = "IN ('HL', 'Referrer')"


class ReferrerThreadAppendOnly(Exception):
    """Raised on any attempt to modify or remove a Message or Thread_Event (11.5)."""


class ReferrerThread(Base):
    __tablename__ = "referrer_thread"
    __table_args__ = (
        CheckConstraint(f"anchor_type IN ({sql_in(AnchorType)})", name="ck_referrer_thread_anchor"),
        # A job anchor names its job; an account anchor names none.
        CheckConstraint(
            "(anchor_type = 'referral_job') = (referral_job_id IS NOT NULL)",
            name="ck_referrer_thread_anchor_job",
        ),
        CheckConstraint(
            f"created_by_label {_LABEL_CHECK}", name="ck_referrer_thread_created_by_label"
        ),
        CheckConstraint("message_count >= 1", name="ck_referrer_thread_message_count"),
        Index(
            "ix_referrer_thread_referrer_last_message",
            "referrer_account_id",
            text("last_message_at DESC"),
            "id",
        ),
        Index(
            "ix_referrer_thread_job_last_message",
            "referral_job_id",
            text("last_message_at DESC"),
            "id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    anchor_type: Mapped[AnchorType] = mapped_column(string_enum(AnchorType, 16))
    referral_job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("job.id"))
    referrer_account_id: Mapped[uuid.UUID] = mapped_column()
    subject: Mapped[str] = mapped_column(Text)
    created_by_account_id: Mapped[uuid.UUID] = mapped_column()
    created_by_label: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_message_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    message_count: Mapped[int] = mapped_column(Integer)


class ReferrerThreadMessage(Base):
    __tablename__ = "referrer_thread_message"
    __table_args__ = (
        UniqueConstraint("thread_id", "position", name="uq_referrer_thread_message_position"),
        UniqueConstraint(
            "thread_id", "author_account_id", "post_key", name="uq_referrer_thread_message_post_key"
        ),
        CheckConstraint(f"author_label {_LABEL_CHECK}", name="ck_referrer_thread_message_label"),
        CheckConstraint("position >= 1", name="ck_referrer_thread_message_position"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    thread_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("referrer_thread.id"))
    position: Mapped[int] = mapped_column(Integer)
    author_account_id: Mapped[uuid.UUID] = mapped_column()
    author_label: Mapped[str] = mapped_column(String(16))
    body: Mapped[str] = mapped_column(Text)
    post_key: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ReferrerThreadEvent(Base):
    """HL-only activity log: no Message body and no Thread_Subject column exists (13.3)."""

    __tablename__ = "referrer_thread_event"
    __table_args__ = (
        CheckConstraint(
            f"event_type IN ({sql_in(ThreadEventType)})", name="ck_referrer_thread_event_type"
        ),
        CheckConstraint(f"author_label {_LABEL_CHECK}", name="ck_referrer_thread_event_label"),
        Index("ix_referrer_thread_event_thread_created", "thread_id", "created_at", "seq"),
    )
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Global append order; the stable tie-break when reading (13.5).
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    thread_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("referrer_thread.id"))
    event_type: Mapped[ThreadEventType] = mapped_column(string_enum(ThreadEventType, 32))
    actor_account_id: Mapped[uuid.UUID] = mapped_column()
    author_label: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


@event.listens_for(ReferrerThreadMessage, "before_update")
@event.listens_for(ReferrerThreadMessage, "before_delete")
@event.listens_for(ReferrerThreadEvent, "before_update")
@event.listens_for(ReferrerThreadEvent, "before_delete")
def _reject_mutation(*_: Any) -> None:
    raise ReferrerThreadAppendOnly("Thread messages and events are append-only.")
