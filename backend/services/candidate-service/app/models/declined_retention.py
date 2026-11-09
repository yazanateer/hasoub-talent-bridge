import uuid
from datetime import datetime

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class DeclinedErasureRetention(Base):
    """Cooling-period retention for an erased Declined record (Requirement 14.2).

    Only the Account_Identifier and the decline time, kept so re-registration still
    honours the cooling period (14.3); deleted once it has elapsed.
    """

    __tablename__ = "declined_erasure_retention"

    record_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    account_identifier: Mapped[str] = mapped_column(String(64), index=True)
    declined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
