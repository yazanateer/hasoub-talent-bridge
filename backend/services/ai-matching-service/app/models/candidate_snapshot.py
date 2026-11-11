from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import Boolean, Computed, DateTime, Index, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.matching_enums import EMBEDDING_COLUMN_DIMENSION


class CandidateSnapshot(Base):
    """ai-matching-service's copy of one candidate's matching inputs.

    Filled only through the typed clients (contracts C1 and C2), never from
    candidate-service's database; ``record_id`` and ``account_identifier`` are that
    service's opaque identifiers, with no cross-service foreign key. ``profile``
    holds no contact field. A row is ``eligible`` only when the record is not
    Declined and has Confirmed_CV_Facts (``facts_version_id`` set), so a parsed but
    unconfirmed CV never reaches search or scoring (Requirements 4.3, 5.9).
    ``search_text`` is built only from the profile, the confirmed facts and
    AI-usable notes; no human-only note can be in it (Requirement 6.1).
    """

    __tablename__ = "candidate_snapshot"
    __table_args__ = (
        # Exhaustive "which candidates have skill X" queries (Requirement 5.3).
        Index("ix_candidate_snapshot_skills", "skills", postgresql_using="gin"),
        Index("ix_candidate_snapshot_search_tsv", "search_tsv", postgresql_using="gin"),
    )

    record_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    # Row-level rule for the Candidate endpoints.
    account_identifier: Mapped[str] = mapped_column(String(64), index=True)
    lifecycle_state: Mapped[str] = mapped_column(String(32))
    eligible: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    # Input identifier of every result computed from this snapshot (Requirement 7.4).
    facts_version_id: Mapped[str | None] = mapped_column(String(64))
    profile: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # Confirmed_CV_Facts.facts verbatim; empty until a version is Confirmed.
    facts: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    # Canonical skill tokens.
    skills: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'::text[]"))
    location_norm: Mapped[str | None] = mapped_column(String(100))
    years_experience: Mapped[int | None] = mapped_column(Integer)
    search_text: Mapped[str] = mapped_column(Text, server_default=text("''"))
    # 'simple' configuration: no stemming, so Arabic, Hebrew and English tokens
    # are matched as written.
    search_tsv: Mapped[Any] = mapped_column(
        TSVECTOR, Computed("to_tsvector('simple', search_text)", persisted=True)
    )
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_COLUMN_DIMENSION))
    # sha256 of the AI-usable notes' (id, updated_at) pairs; "none" without notes.
    notes_fingerprint: Mapped[str] = mapped_column(String(64), server_default=text("'none'"))
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
