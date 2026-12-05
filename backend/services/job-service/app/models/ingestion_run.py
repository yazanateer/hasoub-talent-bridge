import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Index, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import IngestionRunOutcome, IngestionTrigger, sql_in, string_enum


class IngestionRun(Base):
    """One execution of the ingestion across the due Enabled Sources (Requirement 7.1)."""

    __tablename__ = "ingestion_run"
    __table_args__ = (
        CheckConstraint(
            f"trigger IN ({sql_in(IngestionTrigger)})", name="ck_ingestion_run_trigger"
        ),
        CheckConstraint(
            f"outcome IS NULL OR outcome IN ({sql_in(IngestionRunOutcome)})",
            name="ck_ingestion_run_outcome",
        ),
        CheckConstraint(
            "trigger = 'manual' OR started_by IS NULL", name="ck_ingestion_run_started_by"
        ),
        Index("ix_ingestion_run_started", text("started_at DESC"), text("id DESC")),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    trigger: Mapped[IngestionTrigger] = mapped_column(string_enum(IngestionTrigger, 10))
    started_by: Mapped[uuid.UUID | None] = mapped_column()
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[IngestionRunOutcome | None] = mapped_column(
        string_enum(IngestionRunOutcome, 10)
    )
