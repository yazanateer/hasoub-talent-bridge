import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import DeletionStatus

deletion_status_enum = Enum(
    DeletionStatus, name="deletion_status", values_callable=lambda e: [m.value for m in e]
)


class DeletionRequest(Base):
    """A Candidate's request that the Platform erase their data (Requirement 12).

    At most one open request per record (partial unique index, 12.2). The fields
    below ``completed_at`` are erasure working state: the opaque CV version ids
    needed to retry the downstream call (13.7), the Candidate's Account_Identifier
    for that call (job-alerts 5.5; the record itself is overwritten before it), and
    the completion notice address, each held only until the ``Completed`` commit
    (13.13, design D7).
    """

    __tablename__ = "deletion_request"
    __table_args__ = (
        Index(
            "uq_deletion_request_open",
            "record_id",
            unique=True,
            postgresql_where=text(
                "status IN ('Requested', 'Erasing', 'Completed_Pending_Downstream')"
            ),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    record_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("candidate_record.id"), index=True)
    status: Mapped[DeletionStatus] = mapped_column(deletion_status_enum)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The fulfilling HL_Admin's Account_Identifier.
    fulfilled_by: Mapped[str | None] = mapped_column(String(64))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    downstream_cv_version_ids: Mapped[list[str] | None] = mapped_column(JSONB)
    downstream_account_identifier: Mapped[str | None] = mapped_column(String(64))
    pending_notification_email: Mapped[str | None] = mapped_column(String(254))
    pending_notification_locale: Mapped[str | None] = mapped_column(String(16))
    # An error code only, never personal data.
    last_error_code: Mapped[str | None] = mapped_column(String(64))
