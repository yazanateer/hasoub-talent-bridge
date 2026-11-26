import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import Role


class GoogleAttempt(Base):
    """One sign-in with Google, from start to callback (google-sign-in, "Data Models").

    Short-lived. Only hashes of ``state``, the browser binding and the role ticket
    are stored. The PKCE verifier and the nonce are cleared when the attempt ends;
    the ``pending_*`` columns exist only between a "choose a Role" answer and the
    Role choice. No Google token is ever stored (5.3).
    """

    __tablename__ = "google_attempt"
    __table_args__ = (
        CheckConstraint(
            "intent IN ('sign_in', 'sign_up', 'link')", name="ck_google_attempt_intent"
        ),
        CheckConstraint(
            "role IS NULL OR role IN ('Candidate', 'Referrer')", name="ck_google_attempt_role"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    state_hash: Mapped[str] = mapped_column(String(64), unique=True)
    binding_hash: Mapped[str] = mapped_column(String(64))
    ticket_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    nonce: Mapped[str | None] = mapped_column(String(64))
    code_verifier: Mapped[str | None] = mapped_column(String(128))
    intent: Mapped[str] = mapped_column(String(8))
    # Reuses the account_role enum type; never HL_Admin (check constraint).
    role: Mapped[Role | None] = mapped_column(
        Enum(
            Role,
            name="account_role",
            values_callable=lambda e: [m.value for m in e],
            create_type=False,
        )
    )
    # Set for intent "link" only: the signed-in Account that asked to link Google.
    account_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("account.id", ondelete="CASCADE")
    )
    return_to: Mapped[str | None] = mapped_column(String(2048))
    pending_subject: Mapped[str | None] = mapped_column(String(255))
    pending_email: Mapped[str | None] = mapped_column(String(254))
    pending_name: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
