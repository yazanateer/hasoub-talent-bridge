import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.matching_enums import Band, band_enum


class MatchResult(Base):
    """The stored Suitability_Score of one Candidate for one Job (Requirement 1).

    One row per pair. ``components`` is the deterministic score breakdown, kept so
    a score can be reproduced and explained (NFR 2.2); ``explanation`` holds only
    grounded items, each with its evidence. ``facts_version_id``, ``job_version``
    and ``notes_fingerprint`` are the input identifiers the row was computed from:
    the row is current exactly when they equal the snapshots' values and ``stale``
    is false (Requirement 7.4). A failed recompute keeps the last good row, marks
    it stale and counts the failure (Requirement 7.6).
    """

    __tablename__ = "match_result"
    __table_args__ = (
        UniqueConstraint("record_id", "job_id"),
        CheckConstraint("score BETWEEN 0 AND 100", name="ck_match_result_score_range"),
        # Per-job ranking reads (Requirement 4.1).
        Index("ix_match_result_job_score", "job_id", "score"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    record_id: Mapped[str] = mapped_column(String(64), index=True)
    job_id: Mapped[str] = mapped_column(String(64))
    score: Mapped[int] = mapped_column(Integer)
    band: Mapped[Band] = mapped_column(band_enum)
    explanation: Mapped[dict[str, Any]] = mapped_column(JSONB)
    components: Mapped[dict[str, Any]] = mapped_column(JSONB)
    facts_version_id: Mapped[str] = mapped_column(String(64))
    job_version: Mapped[int] = mapped_column(Integer)
    notes_fingerprint: Mapped[str] = mapped_column(String(64))
    stale: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    failure_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
