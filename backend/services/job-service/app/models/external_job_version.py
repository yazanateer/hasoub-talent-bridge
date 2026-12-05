import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import (
    NormalizationStatus,
    Presence,
    ReviewKind,
    ReviewStatus,
    sql_in,
    string_enum,
)


class ExternalJobVersion(Base):
    """One distinct content state of an External_Job, with its Provenance, its
    Normalized_Job and its two separate statuses (Requirements 8, 10, 13).

    A version table, not a mutable row: Provenance is kept per content state (8.1),
    a change review diffs against the last *decided* version (13.4), and "content
    unchanged" (9.5) compares ``content_hash`` with the current version's.
    ``source_content`` is kept apart from ``normalized_job`` and is never replaced
    by it (8.2); it becomes null after the retention period (8.5).
    """

    __tablename__ = "external_job_version"
    __table_args__ = (
        CheckConstraint(
            f"normalization_status IN ({sql_in(NormalizationStatus)})",
            name="ck_external_job_version_normalization_status",
        ),
        CheckConstraint(
            f"review_status IN ({sql_in(ReviewStatus)})",
            name="ck_external_job_version_review_status",
        ),
        CheckConstraint(
            f"review_kind IS NULL OR review_kind IN ({sql_in(ReviewKind)})",
            name="ck_external_job_version_review_kind",
        ),
        CheckConstraint(
            f"presence IN ({sql_in(Presence)})", name="ck_external_job_version_presence"
        ),
        CheckConstraint(
            "normalization_attempts >= 0", name="ck_external_job_version_normalization_attempts"
        ),
        Index("ix_external_job_version_job_created", "external_job_id", "created_at"),
        Index(
            "ix_review_queue",
            "review_status",
            "presence",
            postgresql_where=text("review_status = 'Pending_Review'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    external_job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("external_job.id"))
    ingestion_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ingestion_run.id"))
    title: Mapped[str] = mapped_column(String(500))
    location_text: Mapped[str] = mapped_column(String(500))
    canonical_source_url: Mapped[str] = mapped_column(String(2048))
    apply_url: Mapped[str | None] = mapped_column(String(2048))
    posted_at: Mapped[date | None] = mapped_column(Date)
    updated_at_source: Mapped[date | None] = mapped_column(Date)
    source_content: Mapped[str | None] = mapped_column(Text)
    source_content_truncated: Mapped[bool] = mapped_column(
        Boolean, server_default=text("false"), default=False
    )
    content_hash: Mapped[str] = mapped_column(String(64))
    normalization_status: Mapped[NormalizationStatus] = mapped_column(
        string_enum(NormalizationStatus, 10)
    )
    normalization_attempts: Mapped[int] = mapped_column(default=0)
    normalized_job: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    review_status: Mapped[ReviewStatus] = mapped_column(string_enum(ReviewStatus, 14))
    review_kind: Mapped[ReviewKind | None] = mapped_column(string_enum(ReviewKind, 18))
    # A copy of the job's Presence, kept in step by presence.py; the queue index needs it.
    presence: Mapped[Presence] = mapped_column(string_enum(Presence, 8))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
