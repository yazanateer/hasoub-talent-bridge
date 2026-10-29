import uuid
from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class StructuredExtraction(Base):
    """The structured result for one CV version: a set of grounded fields.

    A parsing artifact, never canonical candidate data; candidate-service persists
    facts only after the candidate confirms them (Requirements 3.3, 4.7). One row
    per version (5.4).
    """

    __tablename__ = "structured_extraction"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    cv_version_id: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    fields: Mapped[list["ExtractedField"]] = relationship(
        back_populates="extraction",
        cascade="all, delete-orphan",
        order_by="ExtractedField.position",
        lazy="selectin",
    )


class ExtractedField(Base):
    """One extracted value with its Field_Confidence and Field_Provenance (4.4).

    Admitted only when ``[provenance_start, provenance_end)`` is a valid span of
    the version's Raw_Extraction whose text matches the value, so no value is
    fabricated (Requirement 4.5). ``name`` is unique within an extraction.
    """

    __tablename__ = "extracted_field"
    __table_args__ = (UniqueConstraint("extraction_id", "name"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    extraction_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("structured_extraction.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(100))
    value: Mapped[str] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Float)
    provenance_start: Mapped[int] = mapped_column(Integer)
    provenance_end: Mapped[int] = mapped_column(Integer)

    extraction: Mapped[StructuredExtraction] = relationship(back_populates="fields")
