import uuid
from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, String, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.matching_enums import (
    MatchTaskKind,
    MatchTaskStatus,
    match_task_kind_enum,
    match_task_status_enum,
)


class MatchTask(Base):
    """One queued recompute, the same shape as ``ParseJob``.

    The partial unique index allows at most one pending (queued or processing)
    task per ``(kind, record_id, job_id)`` target, so a duplicate event or an
    overlapping reconcile never schedules a second compute (Requirement 7.7).
    NULLS NOT DISTINCT matters: ``record_id`` or ``job_id`` is null for most kinds,
    and null targets must still collide.
    """

    __tablename__ = "match_task"
    __table_args__ = (
        Index(
            "uq_match_task_pending",
            "kind",
            "record_id",
            "job_id",
            unique=True,
            postgresql_where=text("status IN ('queued', 'processing')"),
            postgresql_nulls_not_distinct=True,
        ),
    )
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    kind: Mapped[MatchTaskKind] = mapped_column(match_task_kind_enum)
    record_id: Mapped[str | None] = mapped_column(String(64))
    job_id: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[MatchTaskStatus] = mapped_column(match_task_status_enum, index=True)
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
