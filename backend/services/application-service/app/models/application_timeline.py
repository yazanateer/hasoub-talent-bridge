import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    String,
    event,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import ActorKind, ApplicationStatus, sql_in, string_enum


class TimelineEntryImmutable(Exception):
    """Raised on any attempt to modify or remove a timeline entry (6.2)."""


class ApplicationTimelineEntry(Base):
    """Append-only Application_Timeline: one row per status transition.

    ``id`` is the append order, the stable tie-break when reading. Rows carry ids
    and statuses only: no job text, profile data, CV content or note (6.7).
    """

    __tablename__ = "application_timeline_entry"
    __table_args__ = (
        CheckConstraint(
            f"from_status IS NULL OR from_status IN ({sql_in(ApplicationStatus)})",
            name="ck_application_timeline_entry_from_status",
        ),
        CheckConstraint(
            f"to_status IN ({sql_in(ApplicationStatus)})",
            name="ck_application_timeline_entry_to_status",
        ),
        CheckConstraint(
            f"actor_kind IN ({sql_in(ActorKind)})",
            name="ck_application_timeline_entry_actor_kind",
        ),
        Index("ix_application_timeline_entry_application", "application_id", "created_at", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    application_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("application.id"))
    # Null only for the creation entry.
    from_status: Mapped[ApplicationStatus | None] = mapped_column(
        string_enum(ApplicationStatus, 32)
    )
    to_status: Mapped[ApplicationStatus] = mapped_column(string_enum(ApplicationStatus, 32))
    # The acting Account_Identifier, or ``system``.
    actor_id: Mapped[str] = mapped_column(String(64))
    actor_kind: Mapped[ActorKind] = mapped_column(string_enum(ActorKind, 16))
    is_override: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


@event.listens_for(ApplicationTimelineEntry, "before_update")
@event.listens_for(ApplicationTimelineEntry, "before_delete")
def _reject_mutation(*_: Any) -> None:
    raise TimelineEntryImmutable("Application timeline entries are append-only.")
