import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Integer, String, UniqueConstraint, event
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.matching_enums import Band, band_enum


class OverrideLogImmutable(Exception):
    """Raised on any attempt to modify or remove an Override_Log entry (NFR 2.1)."""


class JobShortlist(Base):
    """A Recommendation_Action: an HL_Admin put a Candidate on a Job's shortlist."""

    __tablename__ = "job_shortlist"
    __table_args__ = (UniqueConstraint("job_id", "record_id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    job_id: Mapped[str] = mapped_column(String(64), index=True)
    record_id: Mapped[str] = mapped_column(String(64))
    actor_account_identifier: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class OverrideLog(Base):
    """Append-only record of a confirmed below-threshold recommendation (4.5).

    Holds the acting HL_Admin, the Candidate, the Job and the score and band at the
    moment of the action. Rows are only ever inserted; the listeners below reject
    any ORM update or delete. ``id`` is the idempotency key of the timeline event
    sent to candidate-service.
    """

    __tablename__ = "override_log"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    job_id: Mapped[str] = mapped_column(String(64), index=True)
    record_id: Mapped[str] = mapped_column(String(64), index=True)
    actor_account_identifier: Mapped[str] = mapped_column(String(64))
    score: Mapped[int] = mapped_column(Integer)
    band: Mapped[Band] = mapped_column(band_enum)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


@event.listens_for(OverrideLog, "before_update")
@event.listens_for(OverrideLog, "before_delete")
def _reject_mutation(*_: Any) -> None:
    raise OverrideLogImmutable("Override log entries are append-only.")
