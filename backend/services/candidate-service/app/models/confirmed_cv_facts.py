import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ConfirmedCvFacts(Base):
    """Canonical CV-derived facts a candidate explicitly confirmed for one version.

    A row exists only for a Confirmed version (Requirement 6.7) and is written only
    by an explicit candidate confirmation (Requirements 3.4, 7.4). These are the
    only CV-derived data eligible for later search and matching (Requirement 7.8).
    ``version_id`` is unique, so a retried confirmation can never duplicate facts.
    """

    __tablename__ = "confirmed_cv_facts"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cv_version.id"), unique=True)
    facts: Mapped[dict[str, Any]] = mapped_column(JSONB)
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
