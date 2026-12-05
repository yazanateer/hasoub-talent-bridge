import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import DuplicateOtherKind, DuplicateStrength, sql_in, string_enum


class DuplicateFlag(Base):
    """A marker that a Review_Item may duplicate another record (Requirement 12).

    It never changes, merges, hides or rejects either record (12.4).
    """

    __tablename__ = "duplicate_flag"
    __table_args__ = (
        CheckConstraint(
            f"strength IN ({sql_in(DuplicateStrength)})", name="ck_duplicate_flag_strength"
        ),
        CheckConstraint(
            f"other_kind IN ({sql_in(DuplicateOtherKind)})", name="ck_duplicate_flag_other_kind"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    external_job_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("external_job_version.id"), index=True
    )
    strength: Mapped[DuplicateStrength] = mapped_column(string_enum(DuplicateStrength, 8))
    other_kind: Mapped[DuplicateOtherKind] = mapped_column(string_enum(DuplicateOtherKind, 12))
    other_id: Mapped[uuid.UUID] = mapped_column()
    signals: Mapped[list[str]] = mapped_column(JSONB)
    # Set when an HL_Admin approves with an explicit confirmation (12.6).
    confirmed_by: Mapped[uuid.UUID | None] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
