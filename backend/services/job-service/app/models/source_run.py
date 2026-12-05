import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import SourceRunOutcome, sql_in, string_enum

COUNT_COLUMNS = (
    "fetched",
    "malformed",
    "new",
    "changed",
    "unchanged",
    "pending_review",
    "missing",
    "expired",
)


class SourceRun(Base):
    """The result of reading one Source in one Ingestion_Run (Requirement 7.2, 7.3).

    ``error_category``/``error_message`` come from a fixed vocabulary that carries no
    source content, credential or internal address.
    """

    __tablename__ = "source_run"
    __table_args__ = (
        CheckConstraint(f"outcome IN ({sql_in(SourceRunOutcome)})", name="ck_source_run_outcome"),
        CheckConstraint(
            " AND ".join(f"{name} >= 0" for name in COUNT_COLUMNS), name="ck_source_run_counts"
        ),
        Index("ix_source_run_source_started", "external_source_id", "started_at"),
        Index("ix_source_run_ingestion_run", "ingestion_run_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    ingestion_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ingestion_run.id"))
    external_source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("external_source.id"))
    outcome: Mapped[SourceRunOutcome] = mapped_column(string_enum(SourceRunOutcome, 24))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    fetched: Mapped[int] = mapped_column(default=0)
    malformed: Mapped[int] = mapped_column(default=0)
    new: Mapped[int] = mapped_column(default=0)
    changed: Mapped[int] = mapped_column(default=0)
    unchanged: Mapped[int] = mapped_column(default=0)
    pending_review: Mapped[int] = mapped_column(default=0)
    missing: Mapped[int] = mapped_column(default=0)
    expired: Mapped[int] = mapped_column(default=0)
    error_category: Mapped[str | None] = mapped_column(String(40))
    error_message: Mapped[str | None] = mapped_column(String(200))
