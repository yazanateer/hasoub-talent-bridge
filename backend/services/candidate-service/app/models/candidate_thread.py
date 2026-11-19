"""Candidate_Threads and their Messages (threads Requirements 1, 2, 10, 11).

A Candidate_Thread is attached to exactly one Candidate_Record, fixed at
creation. Its subject and anchor are never updated; only ``last_message_at`` and
``message_count`` move, under the thread row lock, when a Message is appended.
Messages are append-only: the listeners below reject any ORM update or delete,
and the only removal path is Erasure, which uses a Core DELETE (Requirement 18).
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    event,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

# Author_Label values on a Candidate_Thread (Requirement 10.1).
LABEL_HL = "HL"
LABEL_CANDIDATE = "Candidate"
CANDIDATE_THREAD_LABELS = (LABEL_HL, LABEL_CANDIDATE)
_LABEL_CHECK = "IN ('HL', 'Candidate')"


class MessageImmutable(Exception):
    """Raised on any attempt to modify or remove a Message through the ORM (11.5)."""


class CandidateThread(Base):
    __tablename__ = "candidate_thread"
    __table_args__ = (
        CheckConstraint(
            f"created_by_label {_LABEL_CHECK}", name="ck_candidate_thread_created_by_label"
        ),
        CheckConstraint("message_count >= 1", name="ck_candidate_thread_message_count"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    candidate_record_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("candidate_record.id"))
    subject: Mapped[str] = mapped_column(Text)
    created_by_account_id: Mapped[str] = mapped_column(String(64))
    created_by_label: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Creation timestamp of the newest Message (3.1).
    last_message_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Total Messages; the next Message gets position message_count + 1 (design 5).
    message_count: Mapped[int] = mapped_column(Integer)


# Serves the per-record list, ordered by last-Message time descending, id ascending (3.1).
Index(
    "ix_candidate_thread_record_last_message",
    CandidateThread.candidate_record_id,
    CandidateThread.last_message_at.desc(),
    CandidateThread.id,
)


class CandidateThreadMessage(Base):
    __tablename__ = "candidate_thread_message"
    __table_args__ = (
        UniqueConstraint("thread_id", "position", name="uq_candidate_thread_message_position"),
        UniqueConstraint(
            "thread_id",
            "author_account_id",
            "post_key",
            name="uq_candidate_thread_message_post_key",
        ),
        CheckConstraint(f"author_label {_LABEL_CHECK}", name="ck_candidate_thread_message_label"),
        CheckConstraint("position >= 1", name="ck_candidate_thread_message_position"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    thread_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("candidate_thread.id", ondelete="CASCADE")
    )
    # 1-based append order within the thread; never changes (11.7).
    position: Mapped[int] = mapped_column(Integer)
    author_account_id: Mapped[str] = mapped_column(String(64))
    author_label: Mapped[str] = mapped_column(String(16))
    body: Mapped[str] = mapped_column(Text)
    post_key: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


@event.listens_for(CandidateThreadMessage, "before_update")
@event.listens_for(CandidateThreadMessage, "before_delete")
def _reject_mutation(*_: Any) -> None:
    raise MessageImmutable("Thread messages are append-only.")
