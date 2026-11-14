import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Identity, Index
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import JobReason, JobStatus, sql_in, string_enum


class JobStatusHistory(Base):
    """Append-only Job_Status_History. No update or delete code path exists, and the
    ``job_status_history_immutable`` trigger rejects both in the database (8.11).
    ``id`` is the append order; ``from_status`` is null only for the Created entry."""

    __tablename__ = "job_status_history"
    __table_args__ = (
        CheckConstraint(
            f"from_status IS NULL OR from_status IN ({sql_in(JobStatus)})",
            name="ck_job_status_history_from_status",
        ),
        CheckConstraint(
            f"to_status IN ({sql_in(JobStatus)})", name="ck_job_status_history_to_status"
        ),
        CheckConstraint(f"reason IN ({sql_in(JobReason)})", name="ck_job_status_history_reason"),
        Index("ix_job_status_history_job_created", "job_id", "created_at", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("job.id"))
    from_status: Mapped[JobStatus | None] = mapped_column(string_enum(JobStatus, 6))
    to_status: Mapped[JobStatus] = mapped_column(string_enum(JobStatus, 6))
    actor_id: Mapped[uuid.UUID] = mapped_column()
    reason: Mapped[JobReason] = mapped_column(string_enum(JobReason, 10))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
