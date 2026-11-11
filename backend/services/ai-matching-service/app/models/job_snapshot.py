from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import DateTime, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.matching_enums import EMBEDDING_COLUMN_DIMENSION


class JobSnapshot(Base):
    """ai-matching-service's copy of one job's matching inputs (contract C4).

    ``job_id`` is the job source's opaque identifier; ``version`` increments on
    every edit of the requirements or description and is the Job input identifier
    stored on each result (Requirement 7.4). Only ``Open`` jobs are scored.
    """

    __tablename__ = "job_snapshot"

    job_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(32), index=True)
    title: Mapped[str] = mapped_column(String(300))
    company_name: Mapped[str] = mapped_column(String(300))
    location: Mapped[str | None] = mapped_column(String(200))
    remote: Mapped[str | None] = mapped_column(String(32))
    employment_type: Mapped[str | None] = mapped_column(String(32))
    seniority: Mapped[str | None] = mapped_column(String(32))
    description: Mapped[str] = mapped_column(Text)
    # Canonical skill tokens.
    required_skills: Mapped[list[str]] = mapped_column(
        ARRAY(Text), server_default=text("'{}'::text[]")
    )
    nice_to_have_skills: Mapped[list[str]] = mapped_column(
        ARRAY(Text), server_default=text("'{}'::text[]")
    )
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_COLUMN_DIMENSION))
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
