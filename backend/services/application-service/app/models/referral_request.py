"""Referral_Request and its append-only Referral_History (referral-requests 2, 3, 4).

A Referral_Request stores identifiers, its status and timestamps only: no Job
field, no referral link, no Candidate profile data and no free text (4.8, 11.2,
A4). ``owning_referrer_account_id`` and ``forwarded_at`` are set once, by the
Forward_Action, and never cleared (7.7).
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    String,
    UniqueConstraint,
    event,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.orm.base import NO_VALUE

from app.db.base import Base
from app.models.enums import ReferralActorKind, ReferralStatus, sql_in, string_enum


class ReferralRequestColumnImmutable(Exception):
    """Raised on any attempt to change a Referral_Request's Candidate or Job (2.7)."""


class ReferralHistoryEntryImmutable(Exception):
    """Raised on any attempt to modify or remove a Referral_History entry (4.2)."""


class ReferralRequest(Base):
    """One Candidate's request for a referral on one Referral_Job."""

    __tablename__ = "referral_request"
    __table_args__ = (
        # One request per Candidate per Job in every status, enforced by the store
        # (2.1, 2.5, A2).
        UniqueConstraint(
            "candidate_account_id", "job_id", name="uq_referral_request_candidate_job"
        ),
        CheckConstraint(f"status IN ({sql_in(ReferralStatus)})", name="ck_referral_request_status"),
        Index(
            "ix_referral_request_candidate_changed",
            "candidate_account_id",
            text("status_changed_at DESC"),
            text("id DESC"),
        ),
        Index("ix_referral_request_admin_changed", text("status_changed_at DESC"), text("id DESC")),
        Index(
            "ix_referral_request_referrer_forwarded",
            "owning_referrer_account_id",
            text("forwarded_at DESC"),
            text("id DESC"),
            postgresql_where=text("owning_referrer_account_id IS NOT NULL"),
        ),
        Index(
            "ix_referral_request_admin_filters",
            "status",
            "job_id",
            "candidate_account_id",
            "created_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Opaque identifiers owned by identity-service and job-service: no foreign key.
    candidate_account_id: Mapped[uuid.UUID] = mapped_column()
    job_id: Mapped[uuid.UUID] = mapped_column()
    status: Mapped[ReferralStatus] = mapped_column(string_enum(ReferralStatus, 32))
    owning_referrer_account_id: Mapped[uuid.UUID | None] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status_changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    forwarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


def _reject_change(_target: ReferralRequest, value: Any, oldvalue: Any, _initiator: Any) -> None:
    if oldvalue is not NO_VALUE and oldvalue is not None and value != oldvalue:
        raise ReferralRequestColumnImmutable(
            "A referral request's candidate and job can never be changed."
        )


event.listen(ReferralRequest.candidate_account_id, "set", _reject_change)
event.listen(ReferralRequest.job_id, "set", _reject_change)


class ReferralRequestHistoryEntry(Base):
    """Append-only Referral_History: one row per creation or status transition.

    ``id`` is the append order, the stable tie-break when reading. Rows carry ids,
    statuses, the actor and a timestamp only (4.8).
    """

    __tablename__ = "referral_request_history"
    __table_args__ = (
        CheckConstraint(
            f"from_status IS NULL OR from_status IN ({sql_in(ReferralStatus)})",
            name="ck_referral_request_history_from_status",
        ),
        CheckConstraint(
            f"to_status IN ({sql_in(ReferralStatus)})",
            name="ck_referral_request_history_to_status",
        ),
        CheckConstraint(
            f"actor_kind IN ({sql_in(ReferralActorKind)})",
            name="ck_referral_request_history_actor_kind",
        ),
        Index("ix_referral_request_history_request", "request_id", "created_at", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("referral_request.id"))
    # Null only for the creation entry.
    from_status: Mapped[ReferralStatus | None] = mapped_column(string_enum(ReferralStatus, 32))
    to_status: Mapped[ReferralStatus] = mapped_column(string_enum(ReferralStatus, 32))
    # The acting Account_Identifier; there is no system actor in this feature (3.9).
    actor_id: Mapped[str] = mapped_column(String(64))
    actor_kind: Mapped[ReferralActorKind] = mapped_column(string_enum(ReferralActorKind, 16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


@event.listens_for(ReferralRequestHistoryEntry, "before_update")
@event.listens_for(ReferralRequestHistoryEntry, "before_delete")
def _reject_mutation(*_: Any) -> None:
    raise ReferralHistoryEntryImmutable("Referral history entries are append-only.")
