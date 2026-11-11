import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import MeetingFormat, MeetingStatus, OutcomeDecision
from app.models.scheduling_request import meeting_format_enum

meeting_status_enum = Enum(
    MeetingStatus,
    name="meeting_status",
    values_callable=lambda e: [m.value for m in e],
)
outcome_decision_enum = Enum(
    OutcomeDecision,
    name="meeting_outcome_decision",
    values_callable=lambda e: [m.value for m in e],
)


class Meeting(Base):
    """The confirmed one-on-one appointment; one row that survives rescheduling.

    A reschedule updates this row in place (same id, so the same calendar UID)
    with ``ics_sequence`` incremented, and re-points ``scheduling_request_id`` at
    the request that agreed the new time. At most one Meeting per record is
    Confirmed (partial unique index). The Meeting_Outcome lives in its own table
    so no Candidate-facing query of this table can return the write-up.
    """

    __tablename__ = "meeting"
    __table_args__ = (
        Index(
            "uq_meeting_confirmed_record",
            "record_id",
            unique=True,
            postgresql_where=text("status = 'Confirmed'"),
        ),
        Index("ix_meeting_status_start_utc", "status", "start_utc"),
        CheckConstraint("duration_minutes BETWEEN 15 AND 120", name="ck_meeting_duration_minutes"),
    )
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    record_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("candidate_record.id"), index=True)
    # The request whose slot is the Meeting's current time.
    scheduling_request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scheduling_request.id"))
    # The HL_Admin who proposed the agreed slot; receives admin-side email.
    owner_admin_account_id: Mapped[str] = mapped_column(String(64))
    start_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    duration_minutes: Mapped[int] = mapped_column(SmallInteger)
    meeting_format: Mapped[MeetingFormat] = mapped_column(meeting_format_enum)
    format_detail: Mapped[str] = mapped_column(String(2048))
    status: Mapped[MeetingStatus] = mapped_column(meeting_status_enum)
    # Sequence number of the latest Calendar_Invitation sent for this Meeting.
    ics_sequence: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    cancel_reason: Mapped[str | None] = mapped_column(String(500))
    cancelled_by_account_id: Mapped[str | None] = mapped_column(String(64))
    cancelled_by_role: Mapped[str | None] = mapped_column(String(16))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class MeetingOutcome(Base):
    """The HL_Admin's decision and write-up after a Meeting. Internal_Content.

    Read only by HL_Admin paths; never by a Candidate-facing query, a notification
    or any AI input (one-on-one-scheduling 10.10, 10.11, 13.9).
    """

    __tablename__ = "meeting_outcome"
    __table_args__ = (
        CheckConstraint(
            "char_length(btrim(write_up)) BETWEEN 1 AND 10000",
            name="ck_meeting_outcome_write_up_length",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    meeting_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("meeting.id"), unique=True)
    decision: Mapped[OutcomeDecision] = mapped_column(outcome_decision_enum)
    write_up: Mapped[str] = mapped_column(Text)
    recorded_by_account_id: Mapped[str] = mapped_column(String(64))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class MeetingRescheduleRequest(Base):
    """A candidate's request to reschedule a confirmed Meeting (5.2)."""

    __tablename__ = "meeting_reschedule_request"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    meeting_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("meeting.id"), index=True)
    requested_by_account_id: Mapped[str] = mapped_column(String(64))
    reason: Mapped[str | None] = mapped_column(String(500))
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
