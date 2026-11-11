import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Integer, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class CvGuidance(Base):
    """Stored CV_Guidance for a Candidate, general or for one Job (Requirement 3).

    ``job_id`` is null for the general guidance. NULLS NOT DISTINCT makes the pair
    unique in both cases, so a Candidate has at most one general guidance and one
    per Job. ``items`` holds at most seven grounded suggestions.
    """

    __tablename__ = "cv_guidance"
    __table_args__ = (UniqueConstraint("record_id", "job_id", postgresql_nulls_not_distinct=True),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    record_id: Mapped[str] = mapped_column(String(64), index=True)
    job_id: Mapped[str | None] = mapped_column(String(64))
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    facts_version_id: Mapped[str] = mapped_column(String(64))
    job_version: Mapped[int | None] = mapped_column(Integer)
    stale: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
