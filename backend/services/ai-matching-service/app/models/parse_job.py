import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ParseJobStatus(enum.StrEnum):
    """Internal processing state; candidate-service owns the observable Parse_Status."""

    QUEUED = "queued"
    PROCESSING = "processing"
    PARSED = "parsed"
    FAILED = "failed"


class ParseJob(Base):
    """One parse attempt for one CV version.

    ``cv_version_id`` is candidate-service's opaque id: there is no cross-service
    foreign key. ``(cv_version_id, attempt)`` is the idempotency key, so a repeated
    request for the same attempt finds the existing job (Requirements 5.4, 8.4).
    The request's URLs are kept so the worker can process the job after dequeue.
    """

    __tablename__ = "parse_job"
    __table_args__ = (UniqueConstraint("cv_version_id", "attempt"),)
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    cv_version_id: Mapped[str] = mapped_column(String(64), index=True)
    attempt: Mapped[int] = mapped_column(Integer)
    status: Mapped[ParseJobStatus] = mapped_column(
        Enum(
            ParseJobStatus,
            name="parse_job_status",
            values_callable=lambda e: [m.value for m in e],
        )
    )
    file_url: Mapped[str] = mapped_column(Text)
    file_type: Mapped[str] = mapped_column(String(100))
    callback_url: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
