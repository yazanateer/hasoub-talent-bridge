import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Index, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import ReminderParty, ReminderStatus

reminder_party_enum = Enum(
    ReminderParty,
    name="meeting_reminder_party",
    values_callable=lambda e: [m.value for m in e],
)
reminder_status_enum = Enum(
    ReminderStatus,
    name="meeting_reminder_status",
    values_callable=lambda e: [m.value for m in e],
)


class MeetingReminder(Base):
    """One planned Reminder per (Meeting, start instant, party).

    The unique key makes a second Reminder for the same party and start
    impossible (8.3); ``Pending -> Dispatching`` is claimed before the send, so a
    Reminder is sent at most once.
    """

    __tablename__ = "meeting_reminder"
    __table_args__ = (
        UniqueConstraint("meeting_id", "start_utc", "party"),
        Index("ix_meeting_reminder_status_due_at", "status", "due_at"),
    )
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    meeting_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("meeting.id"))
    party: Mapped[ReminderParty] = mapped_column(reminder_party_enum)
    recipient_account_id: Mapped[str] = mapped_column(String(64))
    # The Meeting start this Reminder is for; a moved Meeting makes it stale.
    start_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[ReminderStatus] = mapped_column(reminder_status_enum)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
