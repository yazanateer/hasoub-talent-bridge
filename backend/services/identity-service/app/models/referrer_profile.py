import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import ApprovalState

APPROVAL_STATE_VALUES = ", ".join(f"'{state.value}'" for state in ApprovalState)


class ReferrerProfile(Base):
    """A Referrer's profile and HL approval state, one-to-one with the Referrer Account.

    There is deliberately no email column: the Account's email is the contact
    address (referrers-and-jobs 1.8). ``created_at`` is the time the profile
    entered ``Pending_Approval``, its only entry state; edits do not change it.
    """

    __tablename__ = "referrer_profile"
    __table_args__ = (
        CheckConstraint(
            f"approval_state IN ({APPROVAL_STATE_VALUES})",
            name="ck_referrer_profile_approval_state",
        ),
        CheckConstraint(
            "decline_message IS NULL OR approval_state = 'Declined'",
            name="ck_referrer_profile_decline_message",
        ),
        Index("ix_referrer_profile_state_created", "approval_state", "created_at", "account_id"),
    )

    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("account.id", ondelete="RESTRICT"), primary_key=True
    )
    full_name: Mapped[str] = mapped_column(String(200))
    company_name: Mapped[str] = mapped_column(String(200))
    job_title: Mapped[str] = mapped_column(String(150))
    profile_url: Mapped[str | None] = mapped_column(String(2048))
    # varchar(20) with an explicit check (not a native enum type); reads return members.
    approval_state: Mapped[ApprovalState] = mapped_column(
        Enum(
            ApprovalState,
            native_enum=False,
            create_constraint=False,
            length=20,
            values_callable=lambda e: [m.value for m in e],
        )
    )
    decline_message: Mapped[str | None] = mapped_column(Text)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[uuid.UUID | None] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
