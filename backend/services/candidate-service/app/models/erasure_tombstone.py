import uuid
from datetime import datetime

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ErasureTombstone(Base):
    """What remains of an erased record: exactly the four fields of Requirement 14.1."""

    __tablename__ = "erasure_tombstone"

    record_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    erased_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    fulfilled_by: Mapped[str] = mapped_column(String(64))
    deletion_request_id: Mapped[uuid.UUID] = mapped_column()
