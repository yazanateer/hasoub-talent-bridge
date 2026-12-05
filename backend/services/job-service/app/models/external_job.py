import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import Presence, sql_in, string_enum


class ExternalJob(Base):
    """One job as identified in one Source; it persists across runs (Requirement 9).

    ``provider_job_key`` is computed once by ``identity_dedupe.compute_identity_key``
    (Provider job id, else normalized Canonical_Source_URL, else a digest), so the
    unique constraint sees one key column and two overlapping runs can never create
    two rows for one identity (9.8).
    """

    __tablename__ = "external_job"
    __table_args__ = (
        UniqueConstraint(
            "external_source_id", "provider_job_key", name="uq_external_job_source_key"
        ),
        CheckConstraint(f"presence IN ({sql_in(Presence)})", name="ck_external_job_presence"),
        CheckConstraint("missing_streak >= 0", name="ck_external_job_missing_streak"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    external_source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("external_source.id"))
    external_company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("external_company.id"), index=True
    )
    provider_job_key: Mapped[str] = mapped_column(String(512))
    presence: Mapped[Presence] = mapped_column(string_enum(Presence, 8))
    missing_streak: Mapped[int] = mapped_column(default=0)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The Linked_Job created on approval; set only by an HL_Admin approval (16.7, 16.10).
    linked_job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("job.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
