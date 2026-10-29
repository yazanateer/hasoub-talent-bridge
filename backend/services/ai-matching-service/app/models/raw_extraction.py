import uuid
from datetime import datetime

from sqlalchemy import DateTime, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class RawExtraction(Base):
    """The extracted text of one CV version, including OCR_Fallback output.

    A parsing artifact, never canonical candidate data (Requirements 3.3, 4.7).
    One row per version: reprocessing replaces it rather than adding another (5.4).
    """

    __tablename__ = "raw_extraction"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    cv_version_id: Mapped[str] = mapped_column(String(64), unique=True)
    # Multilingual (EN/AR/HE) text as extracted (Requirements 4.1, 4.3).
    text: Mapped[str] = mapped_column(Text)
    # True when OCR_Fallback produced the text (Requirement 4.2).
    used_ocr: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
