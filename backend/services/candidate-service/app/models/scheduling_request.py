import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import MeetingFormat, SchedulingRequestStatus, SlotOrigin

scheduling_request_status_enum = Enum(
    SchedulingRequestStatus,
    name="scheduling_request_status",
    values_callable=lambda e: [m.value for m in e],
)
meeting_format_enum = Enum(
    MeetingFormat,
    name="meeting_format",
    values_callable=lambda e: [m.value for m in e],
)
slot_origin_enum = Enum(
    SlotOrigin,
    name="scheduling_slot_origin",
    values_callable=lambda e: [m.value for m in e],
)


class SchedulingRequest(Base):
    """One attempt to agree a one-on-one time for a candidate record.

    Owns its Slots: the admin's proposal and, at most, the candidate's single
    counter-proposal, told apart by ``origin``. A request that reschedules a
    confirmed Meeting carries ``replaces_meeting_id`` (one-on-one-scheduling 5.1).
    At most one request per record is open (Proposed or Countered), enforced by a
    partial unique index as a backstop to the record-row lock (1.7, 3.6).
    """

    __tablename__ = "scheduling_request"
    __table_args__ = (
        Index(
            "uq_scheduling_request_open_record",
            "record_id",
            unique=True,
            postgresql_where=text("status IN ('Proposed', 'Countered')"),
        ),
    )
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    record_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("candidate_record.id"), index=True)
    status: Mapped[SchedulingRequestStatus] = mapped_column(scheduling_request_status_enum)
    # The HL_Admin who proposed; becomes the Meeting owner when a slot is agreed.
    proposed_by_account_id: Mapped[str] = mapped_column(String(64))
    meeting_format: Mapped[MeetingFormat] = mapped_column(meeting_format_enum)
    format_detail: Mapped[str] = mapped_column(String(2048))
    # meeting and scheduling_request reference each other; this side is added by
    # ALTER after both tables exist.
    replaces_meeting_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(
            "meeting.id", use_alter=True, name="fk_scheduling_request_replaces_meeting_id_meeting"
        )
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    slots: Mapped[list["SchedulingSlot"]] = relationship(
        order_by="(SchedulingSlot.origin, SchedulingSlot.ordinal)",
        lazy="selectin",
        cascade="all, delete-orphan",
    )


class SchedulingSlot(Base):
    """One proposed or counter-proposed time: a UTC start (whole minutes) and a duration.

    Counts (2 to 5 proposed, 1 to 5 counter) are enforced by the rules in
    app/services/slots.py; the schema guards the duration and uniqueness.
    """

    __tablename__ = "scheduling_slot"
    __table_args__ = (
        CheckConstraint(
            "duration_minutes BETWEEN 15 AND 120", name="ck_scheduling_slot_duration_minutes"
        ),
        UniqueConstraint("request_id", "origin", "start_utc"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scheduling_request.id"), index=True)
    origin: Mapped[SlotOrigin] = mapped_column(slot_origin_enum)
    start_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    duration_minutes: Mapped[int] = mapped_column(SmallInteger)
    # Submission order within the proposal or counter-proposal.
    ordinal: Mapped[int] = mapped_column(SmallInteger)
