import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Enum, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import AccountState, Role

# Stored instead of a password hash when an Account has no password: created with
# Google, or its earlier password invalidated (google-sign-in 2.7). No hash function
# produces it, so no password ever matches; the password reset replaces it (4.2).
UNUSABLE_PASSWORD = "!"


class Account(Base):
    __tablename__ = "account"
    __table_args__ = (
        CheckConstraint(
            "preferred_locale IN ('en', 'ar', 'he')", name="ck_account_preferred_locale"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(254))
    # lower(email); the unique constraint makes email uniqueness case-insensitive.
    email_normalized: Mapped[str] = mapped_column(String(254), unique=True)
    hashed_password: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(
        Enum(Role, name="account_role", values_callable=lambda e: [m.value for m in e])
    )
    account_state: Mapped[AccountState] = mapped_column(
        Enum(AccountState, name="account_state", values_callable=lambda e: [m.value for m in e])
    )
    # Recipient_Locale for transactional email (transactional-email, 8.4/8.5).
    preferred_locale: Mapped[str] = mapped_column(String(2), server_default="en", default="en")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    @property
    def has_password(self) -> bool:
        """Whether a password can sign this Account in (google-sign-in 4.1, 4.3)."""
        return self.hashed_password != UNUSABLE_PASSWORD
