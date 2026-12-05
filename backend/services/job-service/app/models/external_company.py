import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.external_source import ExternalSource


class ExternalCompany(Base):
    """A company HL keeps in the External_Job_Feed (external-job-feed Requirement 1)."""

    __tablename__ = "external_company"
    __table_args__ = (
        CheckConstraint("display_name <> ''", name="ck_external_company_display_name"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    display_name: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    sources: Mapped[list["ExternalSource"]] = relationship(
        order_by="ExternalSource.created_at", lazy="selectin", viewonly=True
    )
