import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Text,
    event,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import Presence, RejectionReason, ReviewStatus, sql_in, string_enum


class ExternalJobHistoryAppendOnly(RuntimeError):
    """A history row was about to be updated or deleted (Requirement 21.4)."""


class ExternalJobReviewHistory(Base):
    """Append-only Review_Status history (Requirement 21.2). The
    ``external_job_review_history_immutable`` trigger rejects UPDATE and DELETE.
    ``changed_fields`` holds field names only, never values (16.6)."""

    __tablename__ = "external_job_review_history"
    __table_args__ = (
        CheckConstraint(
            f"from_status IS NULL OR from_status IN ({sql_in(ReviewStatus)})",
            name="ck_external_job_review_history_from_status",
        ),
        CheckConstraint(
            f"to_status IN ({sql_in(ReviewStatus)})",
            name="ck_external_job_review_history_to_status",
        ),
        CheckConstraint(
            f"reason_code IS NULL OR reason_code IN ({sql_in(RejectionReason)})",
            name="ck_external_job_review_history_reason_code",
        ),
        Index(
            "ix_external_job_review_history_version",
            "external_job_version_id",
            "created_at",
            "id",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    external_job_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("external_job_version.id")
    )
    actor_id: Mapped[uuid.UUID] = mapped_column()  # SYSTEM_ACTOR_ID for system changes
    from_status: Mapped[ReviewStatus | None] = mapped_column(string_enum(ReviewStatus, 14))
    to_status: Mapped[ReviewStatus] = mapped_column(string_enum(ReviewStatus, 14))
    reason_code: Mapped[RejectionReason | None] = mapped_column(string_enum(RejectionReason, 12))
    note: Mapped[str | None] = mapped_column(Text)
    changed_fields: Mapped[list[str] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ExternalJobPresenceHistory(Base):
    """Append-only Presence history (Requirement 21.3), guarded by the
    ``external_job_presence_history_immutable`` trigger."""

    __tablename__ = "external_job_presence_history"
    __table_args__ = (
        CheckConstraint(
            f"from_presence IS NULL OR from_presence IN ({sql_in(Presence)})",
            name="ck_external_job_presence_history_from",
        ),
        CheckConstraint(
            f"to_presence IN ({sql_in(Presence)})", name="ck_external_job_presence_history_to"
        ),
        Index("ix_external_job_presence_history_job", "external_job_id", "created_at", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    external_job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("external_job.id"))
    from_presence: Mapped[Presence | None] = mapped_column(string_enum(Presence, 8))
    to_presence: Mapped[Presence] = mapped_column(string_enum(Presence, 8))
    ingestion_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ingestion_run.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


@event.listens_for(ExternalJobReviewHistory, "before_update")
@event.listens_for(ExternalJobReviewHistory, "before_delete")
@event.listens_for(ExternalJobPresenceHistory, "before_update")
@event.listens_for(ExternalJobPresenceHistory, "before_delete")
def _reject_mutation(*_: Any) -> None:
    raise ExternalJobHistoryAppendOnly("External job history is append-only.")
