import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, DateTime, Enum, Identity, Index, String, event
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import ViewType


class AuditEntryImmutable(Exception):
    """Raised on any attempt to modify or remove an audit entry (Requirement 9.8)."""


class FileViewAuditEntry(Base):
    """One HL_Admin view of a candidate file (File_View_Audit_Log).

    Append-only: the listeners below reject ORM updates and deletes and no route
    mutates it. ``record_id`` has no foreign key so entries outlive the record's
    data (14.4). No column can hold a profile field or a note body (9.6).
    """

    __tablename__ = "file_view_audit_entry"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Global append order; the stable tie-break when reading (10.1).
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    admin_identifier: Mapped[str] = mapped_column(String(64))
    record_id: Mapped[uuid.UUID] = mapped_column()
    view_type: Mapped[ViewType] = mapped_column(
        Enum(ViewType, name="file_view_type", values_callable=lambda e: [m.value for m in e])
    )
    # Set for cv_original_file (9.3); nulled by erasure (design D6).
    cv_version_id: Mapped[uuid.UUID | None] = mapped_column()
    viewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


# Serves the newest-first page read (10.1).
Index(
    "ix_file_view_audit_entry_record_viewed",
    FileViewAuditEntry.record_id,
    FileViewAuditEntry.viewed_at.desc(),
    FileViewAuditEntry.seq.desc(),
)


@event.listens_for(FileViewAuditEntry, "before_update")
@event.listens_for(FileViewAuditEntry, "before_delete")
def _reject_mutation(*_: Any) -> None:
    raise AuditEntryImmutable("File view audit entries are append-only.")
