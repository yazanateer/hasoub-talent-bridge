import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, Index, Integer, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import LifecycleState

lifecycle_state_enum = Enum(
    LifecycleState,
    name="candidate_lifecycle_state",
    values_callable=lambda e: [m.value for m in e],
)


class CandidateRecord(Base):
    """A candidate's registration profile and lifecycle state.

    ``account_identifier`` is the identity-service account id stored as a plain
    string: there is no cross-service foreign key. An account has at most one
    current record (partial unique index); a re-registration after the cooling
    period clears ``is_current`` on the prior Declined record and inserts a new one.
    """

    __tablename__ = "candidate_record"
    __table_args__ = (
        Index(
            "uq_candidate_record_current_account",
            "account_identifier",
            unique=True,
            postgresql_where=text("is_current"),
        ),
    )
    # Fetch server-generated timestamps with RETURNING so a record stays fully
    # loaded after commit (async sessions cannot lazy-load expired attributes).
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    account_identifier: Mapped[str] = mapped_column(String(64), index=True)
    is_current: Mapped[bool] = mapped_column(default=True)

    # Required profile fields (Requirement 1.2).
    full_name: Mapped[str] = mapped_column(String(200))
    contact_email: Mapped[str] = mapped_column(String(254))
    phone_number: Mapped[str] = mapped_column(String(20))
    location: Mapped[str] = mapped_column(String(100))
    years_experience: Mapped[int] = mapped_column(Integer)

    # Optional profile fields (Requirement 1.3).
    desired_title: Mapped[str | None] = mapped_column(String(150))
    key_skills: Mapped[list[str] | None] = mapped_column(JSONB)
    preferred_languages: Mapped[list[str] | None] = mapped_column(JSONB)
    profile_url: Mapped[str | None] = mapped_column(String(2048))
    summary: Mapped[str | None] = mapped_column(Text)

    lifecycle_state: Mapped[LifecycleState] = mapped_column(lifecycle_state_enum)
    # Candidate-visible; set only when the record is Declined (Requirement 6.1).
    decline_message: Mapped[str | None] = mapped_column(Text)
    # Recorded decline time for cooling-period evaluation (Requirements 6.5, 7.3).
    declined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set once the record is erased (candidate-file-and-admin-notes 13.16): the row
    # stays as an inert shell for its timeline, and every query treats it as absent.
    erased_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
