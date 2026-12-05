import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class SourceApproval(Base):
    """HL's explicit approval of one Source (Requirement 2.1). A re-approval after a
    disable or an edit inserts a new row; the history is never rewritten (1.9)."""

    __tablename__ = "source_approval"
    __table_args__ = (CheckConstraint("btrim(note) <> ''", name="ck_source_approval_note"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    external_source_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("external_source.id"), index=True
    )
    # Opaque account id, no foreign key (consistent with Job.posted_by).
    approved_by: Mapped[uuid.UUID] = mapped_column()
    note: Mapped[str] = mapped_column(Text)
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
