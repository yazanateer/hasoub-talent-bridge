import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Identity
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class JobEditAudit(Base):
    """One row per applied job edit: field names only, never values (10.5, D10)."""

    __tablename__ = "job_edit_audit"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("job.id"), index=True)
    actor_id: Mapped[uuid.UUID] = mapped_column()
    changed_fields: Mapped[list[str]] = mapped_column(JSONB)
    revision_after: Mapped[int] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
