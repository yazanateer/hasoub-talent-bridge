import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import ParseStatus

parse_status_enum = Enum(
    ParseStatus,
    name="cv_parse_status",
    values_callable=lambda e: [m.value for m in e],
)


class CvDocument(Base):
    """A candidate record's CV: groups its CV_Versions and names the current one.

    One document per candidate record. ``current_version_id`` is set on the first
    upload and moved to each new version on re-upload, so a document with at least
    one version always has exactly one current version (Requirements 3.2, 9.1).
    """

    __tablename__ = "cv_document"
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    record_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("candidate_record.id"), unique=True, index=True
    )
    # use_alter: cv_version references cv_document as well, so the constraint is
    # added after both tables exist.
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("cv_version.id", use_alter=True, name="fk_cv_document_current_version")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
