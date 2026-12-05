import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Identity, Index, event
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import SourceAuditAction, sql_in, string_enum
from app.models.external_job_history import ExternalJobHistoryAppendOnly


class ExternalSourceAudit(Base):
    """Append-only record of who created, edited, approved, disabled, enabled or
    removed a Source, and when (Requirement 21.1). Field names only, never values;
    the ``external_source_audit_immutable`` trigger rejects UPDATE and DELETE."""

    __tablename__ = "external_source_audit"
    __table_args__ = (
        CheckConstraint(
            f"action IN ({sql_in(SourceAuditAction)})", name="ck_external_source_audit_action"
        ),
        Index("ix_external_source_audit_source", "external_source_id", "created_at", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    external_source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("external_source.id"))
    actor_id: Mapped[uuid.UUID] = mapped_column()
    action: Mapped[SourceAuditAction] = mapped_column(string_enum(SourceAuditAction, 8))
    changed_fields: Mapped[list[str]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


@event.listens_for(ExternalSourceAudit, "before_update")
@event.listens_for(ExternalSourceAudit, "before_delete")
def _reject_mutation(*_: Any) -> None:
    raise ExternalJobHistoryAppendOnly("The source audit is append-only.")
