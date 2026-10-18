import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, String, UniqueConstraint, event
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.candidate_record import lifecycle_state_enum
from app.models.enums import LifecycleState, TimelineEventType


class TimelineEntryImmutable(Exception):
    """Raised on any attempt to modify or remove a timeline entry (Requirement 8.3)."""


class CandidateTimelineEntry(Base):
    """Append-only history of a candidate record's transitions and review actions.

    Rows are only ever inserted (see app/services/timeline.py); the mapper
    listeners below reject any ORM update or delete. Entries never carry internal
    review rationale.
    """

    __tablename__ = "candidate_timeline_entry"
    __table_args__ = (UniqueConstraint("record_id", "seq"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Monotonic per-record append order; the stable tie-break when reading (8.4).
    seq: Mapped[int] = mapped_column(Integer)
    record_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("candidate_record.id"), index=True)
    event_type: Mapped[TimelineEventType] = mapped_column(
        Enum(
            TimelineEventType,
            name="candidate_timeline_event_type",
            values_callable=lambda e: [m.value for m in e],
        )
    )
    from_state: Mapped[LifecycleState | None] = mapped_column(lifecycle_state_enum)
    to_state: Mapped[LifecycleState | None] = mapped_column(lifecycle_state_enum)
    # Acting Account_Identifier (Requirement 8.1).
    actor_id: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


@event.listens_for(CandidateTimelineEntry, "before_update")
@event.listens_for(CandidateTimelineEntry, "before_delete")
def _reject_mutation(*_: Any) -> None:
    raise TimelineEntryImmutable("Candidate timeline entries are append-only.")
