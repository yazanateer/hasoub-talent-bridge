import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Index, Integer, UniqueConstraint, event, text
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.orm.base import NO_VALUE

from app.db.base import Base
from app.models.enums import ApplicationStatus, PlacementStatus, sql_in, string_enum


class ApplicationColumnImmutable(Exception):
    """Raised on any attempt to change an Application's Candidate or Job (2.6)."""


class Application(Base):
    """One Candidate's pursuit of one Job.

    Holds the Candidate's Account_Identifier and the Job identifier only: no Job
    field and no candidate profile data is copied here (13.2, A1). Rows are never
    deleted (9.10).
    """

    __tablename__ = "application"
    __table_args__ = (
        # One application per Candidate per Job, enforced by the store (2.1, 2.3).
        UniqueConstraint("candidate_account_id", "job_id", name="uq_application_candidate_job"),
        CheckConstraint(f"status IN ({sql_in(ApplicationStatus)})", name="ck_application_status"),
        CheckConstraint(
            f"placement_status IS NULL OR placement_status IN ({sql_in(PlacementStatus)})",
            name="ck_application_placement_status",
        ),
        Index(
            "ix_application_candidate_changed",
            "candidate_account_id",
            text("status_changed_at DESC"),
            text("id DESC"),
        ),
        Index("ix_application_changed", text("status_changed_at DESC"), text("id DESC")),
        Index(
            "ix_application_job_submitted",
            "job_id",
            postgresql_where=text("submission_marker_at IS NOT NULL"),
        ),
        Index(
            "ix_application_submitted_due",
            "cycle_started_at",
            "id",
            postgresql_where=text("status = 'Submitted'"),
        ),
        Index(
            "ix_application_placement_pending",
            "id",
            postgresql_where=text("placement_status = 'Pending'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Opaque identifiers owned by identity-service and job-service: no foreign key.
    candidate_account_id: Mapped[uuid.UUID] = mapped_column()
    job_id: Mapped[uuid.UUID] = mapped_column()
    status: Mapped[ApplicationStatus] = mapped_column(string_enum(ApplicationStatus, 32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status_changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Submission_Marker: set once, never cleared (3.9, 9.11, 11.11).
    submission_marker_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Nudge_Cycle bookkeeping. cycle_started_at is set exactly while status = Submitted.
    nudge_cycle: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    cycle_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    nudge_email_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    nudge_email_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    # Needs_Attention_Flag is "IS NOT NULL".
    needs_attention_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    placement_status: Mapped[PlacementStatus | None] = mapped_column(
        string_enum(PlacementStatus, 16)
    )
    placement_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    placement_last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @property
    def needs_attention(self) -> bool:
        return self.needs_attention_since is not None


def _reject_change(_target: Application, value: Any, oldvalue: Any, _initiator: Any) -> None:
    if oldvalue is not NO_VALUE and oldvalue is not None and value != oldvalue:
        raise ApplicationColumnImmutable("An application's candidate and job can never be changed.")


event.listen(Application.candidate_account_id, "set", _reject_change)
event.listen(Application.job_id, "set", _reject_change)
