"""referral requests

Revision ID: 0003_referral_requests
Revises: 0002_applications
Create Date: 2026-12-04 23:29:34.016322

Creates referral_request and referral_request_history (referral-requests). Status
and actor columns are plain varchars guarded by named check constraints; no
PostgreSQL enum type is created. The unique pair constraint enforces one request
per Candidate per Job in every status (2.1, 2.5). Generated with autogenerate and
reviewed by hand.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003_referral_requests"
down_revision: str | None = "0002_applications"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATUS_IN = "('Requested', 'Sent_To_Referrer', 'Referred', 'Declined')"
_ACTOR_IN = "('Candidate', 'HL_Admin', 'Referrer')"


def upgrade() -> None:
    op.create_table(
        "referral_request",
        sa.Column("id", sa.Uuid(), nullable=False),
        # Opaque ids owned by identity-service and job-service: no foreign keys.
        sa.Column("candidate_account_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        # Set once by the Forward_Action, never cleared (7.7).
        sa.Column("owning_referrer_account_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status_changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("forwarded_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(f"status IN {_STATUS_IN}", name="ck_referral_request_status"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "candidate_account_id", "job_id", name="uq_referral_request_candidate_job"
        ),
    )
    op.create_index(
        "ix_referral_request_admin_changed",
        "referral_request",
        [sa.literal_column("status_changed_at DESC"), sa.literal_column("id DESC")],
        unique=False,
    )
    op.create_index(
        "ix_referral_request_admin_filters",
        "referral_request",
        ["status", "job_id", "candidate_account_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_referral_request_candidate_changed",
        "referral_request",
        [
            "candidate_account_id",
            sa.literal_column("status_changed_at DESC"),
            sa.literal_column("id DESC"),
        ],
        unique=False,
    )
    op.create_index(
        "ix_referral_request_referrer_forwarded",
        "referral_request",
        [
            "owning_referrer_account_id",
            sa.literal_column("forwarded_at DESC"),
            sa.literal_column("id DESC"),
        ],
        unique=False,
        postgresql_where=sa.text("owning_referrer_account_id IS NOT NULL"),
    )
    op.create_table(
        "referral_request_history",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("from_status", sa.String(length=32), nullable=True),
        sa.Column("to_status", sa.String(length=32), nullable=False),
        sa.Column("actor_id", sa.String(length=64), nullable=False),
        sa.Column("actor_kind", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            f"actor_kind IN {_ACTOR_IN}", name="ck_referral_request_history_actor_kind"
        ),
        sa.CheckConstraint(
            f"from_status IS NULL OR from_status IN {_STATUS_IN}",
            name="ck_referral_request_history_from_status",
        ),
        sa.CheckConstraint(
            f"to_status IN {_STATUS_IN}", name="ck_referral_request_history_to_status"
        ),
        sa.ForeignKeyConstraint(["request_id"], ["referral_request.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_referral_request_history_request",
        "referral_request_history",
        ["request_id", "created_at", "id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_referral_request_history_request", table_name="referral_request_history")
    op.drop_table("referral_request_history")
    op.drop_index(
        "ix_referral_request_referrer_forwarded",
        table_name="referral_request",
        postgresql_where=sa.text("owning_referrer_account_id IS NOT NULL"),
    )
    op.drop_index("ix_referral_request_candidate_changed", table_name="referral_request")
    op.drop_index("ix_referral_request_admin_filters", table_name="referral_request")
    op.drop_index("ix_referral_request_admin_changed", table_name="referral_request")
    op.drop_table("referral_request")
