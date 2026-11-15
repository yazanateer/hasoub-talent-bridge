"""applications

Revision ID: 0002_applications
Revises: 0001_foundation
Create Date: 2026-11-15 12:00:00.000000

Creates application, application_timeline_entry and email_delivery
(applications-external-flow). Status columns are plain varchars guarded by named
check constraints; no PostgreSQL enum type is created for them. The only enum
type is email_delivery_status, from the shared delivery-record mixin.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002_applications"
down_revision: str | None = "0001_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATUS_IN = (
    "('Interested', 'Submitted', 'Interviewing', 'Offer', 'Hired', "
    "'Rejected', 'Withdrawn', 'Declined_By_Candidate', 'Stale')"
)


def upgrade() -> None:
    op.create_table(
        "application",
        sa.Column("id", sa.Uuid(), nullable=False),
        # Opaque ids owned by identity-service and job-service: no foreign keys.
        sa.Column("candidate_account_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status_changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("submission_marker_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("nudge_cycle", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("cycle_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("nudge_email_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "nudge_email_attempts", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column("needs_attention_since", sa.DateTime(timezone=True), nullable=True),
        sa.Column("placement_status", sa.String(length=16), nullable=True),
        sa.Column("placement_attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("placement_last_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "placement_status IS NULL OR placement_status IN ('Pending', 'Succeeded', 'Conflict')",
            name="ck_application_placement_status",
        ),
        sa.CheckConstraint(
            f"status IN {_STATUS_IN}",
            name="ck_application_status",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("candidate_account_id", "job_id", name="uq_application_candidate_job"),
    )
    op.create_index(
        "ix_application_candidate_changed",
        "application",
        [
            "candidate_account_id",
            sa.literal_column("status_changed_at DESC"),
            sa.literal_column("id DESC"),
        ],
        unique=False,
    )
    op.create_index(
        "ix_application_changed",
        "application",
        [sa.literal_column("status_changed_at DESC"), sa.literal_column("id DESC")],
        unique=False,
    )
    op.create_index(
        "ix_application_job_submitted",
        "application",
        ["job_id"],
        unique=False,
        postgresql_where=sa.text("submission_marker_at IS NOT NULL"),
    )
    op.create_index(
        "ix_application_placement_pending",
        "application",
        ["id"],
        unique=False,
        postgresql_where=sa.text("placement_status = 'Pending'"),
    )
    op.create_index(
        "ix_application_submitted_due",
        "application",
        ["cycle_started_at", "id"],
        unique=False,
        postgresql_where=sa.text("status = 'Submitted'"),
    )
    op.create_table(
        "email_delivery",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=64), nullable=False),
        sa.Column(
            "status",
            sa.Enum("Queued", "Accepted", "Sent", "Failed", name="email_delivery_status"),
            nullable=False,
        ),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("template_id", sa.String(length=64), nullable=False),
        sa.Column("recipient_ref", sa.String(length=80), nullable=False),
        sa.Column("correlation_ref", sa.String(length=128), nullable=False),
        sa.Column("actor_id", sa.String(length=64), nullable=True),
        sa.Column("outcome", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_email_delivery_idempotency_key"),
        "email_delivery",
        ["idempotency_key"],
        unique=False,
    )
    op.create_table(
        "application_timeline_entry",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("application_id", sa.Uuid(), nullable=False),
        sa.Column("from_status", sa.String(length=32), nullable=True),
        sa.Column("to_status", sa.String(length=32), nullable=False),
        sa.Column("actor_id", sa.String(length=64), nullable=False),
        sa.Column("actor_kind", sa.String(length=16), nullable=False),
        sa.Column("is_override", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "actor_kind IN ('Candidate', 'HL_Admin', 'System')",
            name="ck_application_timeline_entry_actor_kind",
        ),
        sa.CheckConstraint(
            f"from_status IS NULL OR from_status IN {_STATUS_IN}",
            name="ck_application_timeline_entry_from_status",
        ),
        sa.CheckConstraint(
            f"to_status IN {_STATUS_IN}",
            name="ck_application_timeline_entry_to_status",
        ),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["application.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_application_timeline_entry_application",
        "application_timeline_entry",
        ["application_id", "created_at", "id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_application_timeline_entry_application", table_name="application_timeline_entry"
    )
    op.drop_table("application_timeline_entry")
    op.drop_index(op.f("ix_email_delivery_idempotency_key"), table_name="email_delivery")
    op.drop_table("email_delivery")
    sa.Enum(name="email_delivery_status").drop(op.get_bind(), checkfirst=True)
    op.drop_index(
        "ix_application_submitted_due",
        table_name="application",
        postgresql_where=sa.text("status = 'Submitted'"),
    )
    op.drop_index(
        "ix_application_placement_pending",
        table_name="application",
        postgresql_where=sa.text("placement_status = 'Pending'"),
    )
    op.drop_index(
        "ix_application_job_submitted",
        table_name="application",
        postgresql_where=sa.text("submission_marker_at IS NOT NULL"),
    )
    op.drop_index("ix_application_changed", table_name="application")
    op.drop_index("ix_application_candidate_changed", table_name="application")
    op.drop_table("application")
