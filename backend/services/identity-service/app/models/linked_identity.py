import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

GOOGLE = "google"


class LinkedIdentity(Base):
    """One Google account tied to one Account (google-sign-in, "Data Models").

    Holds only what a later sign-in needs: the provider's stable account id, the
    Account and when the link was made. No email, name, photo or token (5.4, 5.5).
    Deleting the Account deletes the link (5.6).
    """

    __tablename__ = "linked_identity"
    __table_args__ = (
        CheckConstraint("provider IN ('google')", name="ck_linked_identity_provider"),
        UniqueConstraint("provider", "subject", name="uq_linked_identity_provider_subject"),
        UniqueConstraint("account_id", "provider", name="uq_linked_identity_account_provider"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("account.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String(16))
    subject: Mapped[str] = mapped_column(String(255))
    linked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
