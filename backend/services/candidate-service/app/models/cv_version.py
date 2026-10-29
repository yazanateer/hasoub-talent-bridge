import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.cv_document import parse_status_enum
from app.models.enums import ParseStatus


class CvVersion(Base):
    """One uploaded iteration of a CV document.

    ``id`` is the opaque ``cv_version_id`` carried on the ai-matching-service parse
    contract; ai-matching-service holds no foreign key to it. ``storage_ref`` is an
    opaque Object_Storage_Interface reference, never an internal address. The
    Original_File reference and upload metadata never change after insert, so a
    Failed parse or a re-upload preserves them (Requirements 8.2, 9.2).
    """

    __tablename__ = "cv_version"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cv_document.id"), index=True)

    # Original_File reference and upload metadata (Requirement 1.6).
    storage_ref: Mapped[str] = mapped_column(String(512))
    original_file_name: Mapped[str] = mapped_column(String(255))
    detected_file_type: Mapped[str] = mapped_column(String(100))
    file_size_bytes: Mapped[int] = mapped_column(BigInteger)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    # Authoritative observable status (Requirement 6) and the parse attempt, which
    # with ``id`` forms the parse idempotency key (Requirements 5.4, 8.4).
    parse_status: Mapped[ParseStatus] = mapped_column(parse_status_enum)
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    # Corrections retained before confirmation, keyed by field name (Requirement 7.2).
    corrections: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
