"""job tables

Revision ID: 0002_job_tables
Revises: 0001_foundation
Create Date: 2026-11-14 12:10:00.000000

Creates job, job_skill, job_status_history and job_edit_audit (referrers-and-jobs).
Enumerated columns are plain varchars guarded by named check constraints; no
PostgreSQL enum type is created. job_status_history is append-only: the
job_status_history_immutable trigger rejects UPDATE and DELETE.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0002_job_tables"
down_revision: str | None = "0001_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATUS_IN = "('Open', 'Paused', 'Closed')"
_REASON_IN = "('Created', 'Paused', 'Resumed', 'Closed', 'Expired')"


def upgrade() -> None:
    op.create_table(
        "job",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("company_name", sa.String(length=200), nullable=False),
        sa.Column("location", sa.String(length=200), server_default="", nullable=False),
        sa.Column("is_remote", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("employment_type", sa.String(length=16), nullable=False),
        sa.Column("seniority", sa.String(length=8), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("salary_min", sa.BigInteger(), nullable=True),
        sa.Column("salary_max", sa.BigInteger(), nullable=True),
        sa.Column("salary_currency", sa.String(length=3), nullable=True),
        sa.Column("application_link", sa.String(length=2048), nullable=False),
        sa.Column("source", sa.String(length=10), nullable=False),
        # Opaque account id: no foreign key to any identity table.
        sa.Column("posted_by", sa.Uuid(), nullable=False),
        sa.Column("expiry_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=6), nullable=False),
        sa.Column("revision", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("closed_reason", sa.String(length=10), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(status = 'Closed') = (closed_reason IS NOT NULL) "
            "AND (closed_reason IS NULL) = (closed_at IS NULL)",
            name="ck_job_closed_fields",
        ),
        sa.CheckConstraint(
            "closed_reason IS NULL OR closed_reason IN ('Closed', 'Expired')",
            name="ck_job_closed_reason",
        ),
        sa.CheckConstraint(
            "employment_type IN ('Full_Time', 'Part_Time', 'Contract', 'Internship')",
            name="ck_job_employment_type",
        ),
        sa.CheckConstraint("location <> '' OR is_remote", name="ck_job_location_or_remote"),
        sa.CheckConstraint(
            "salary_currency IS NULL OR salary_currency ~ '^[A-Z]{3}$'",
            name="ck_job_salary_currency",
        ),
        sa.CheckConstraint(
            "seniority IN ('Junior', 'Mid', 'Senior', 'Lead')", name="ck_job_seniority"
        ),
        sa.CheckConstraint("source IN ('HL_Posted', 'Referral')", name="ck_job_source"),
        sa.CheckConstraint(f"status IN {_STATUS_IN}", name="ck_job_status"),
        sa.CheckConstraint(
            "(salary_min IS NULL AND salary_max IS NULL AND salary_currency IS NULL) OR "
            "(salary_min IS NOT NULL AND salary_max IS NOT NULL AND salary_currency IS NOT NULL "
            "AND 0 <= salary_min AND salary_min <= salary_max)",
            name="ck_job_salary_range",
        ),
        sa.CheckConstraint("revision >= 1", name="ck_job_revision"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_job_created_id",
        "job",
        [sa.literal_column("created_at DESC"), sa.literal_column("id DESC")],
        unique=False,
    )
    op.create_index(
        "ix_job_posted_by_created",
        "job",
        ["posted_by", sa.literal_column("created_at DESC"), sa.literal_column("id DESC")],
        unique=False,
    )
    # Partial index for the expiry sweep.
    op.create_index(
        "ix_job_open_expiry",
        "job",
        ["status", "expiry_date"],
        unique=False,
        postgresql_where=sa.text("status IN ('Open', 'Paused')"),
    )

    op.create_table(
        "job_skill",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("name_key", sa.String(length=60), nullable=False),
        sa.CheckConstraint("kind IN ('required', 'nice_to_have')", name="ck_job_skill_kind"),
        sa.ForeignKeyConstraint(["job_id"], ["job.id"]),
        sa.PrimaryKeyConstraint("id"),
        # Case-insensitive skill uniqueness across both lists (Requirement 7.4).
        sa.UniqueConstraint("job_id", "name_key", name="uq_job_skill_job_name_key"),
    )
    op.create_index(op.f("ix_job_skill_job_id"), "job_skill", ["job_id"], unique=False)

    op.create_table(
        "job_status_history",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("from_status", sa.String(length=6), nullable=True),
        sa.Column("to_status", sa.String(length=6), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.String(length=10), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            f"from_status IS NULL OR from_status IN {_STATUS_IN}",
            name="ck_job_status_history_from_status",
        ),
        sa.CheckConstraint(f"reason IN {_REASON_IN}", name="ck_job_status_history_reason"),
        sa.CheckConstraint(f"to_status IN {_STATUS_IN}", name="ck_job_status_history_to_status"),
        sa.ForeignKeyConstraint(["job_id"], ["job.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_job_status_history_job_created",
        "job_status_history",
        ["job_id", "created_at", "id"],
        unique=False,
    )
    # Requirement 8.11, enforced below the application (design D11).
    op.execute(
        """
        CREATE FUNCTION job_status_history_immutable() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'job_status_history is append-only';
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER job_status_history_immutable
        BEFORE UPDATE OR DELETE ON job_status_history
        FOR EACH ROW EXECUTE FUNCTION job_status_history_immutable()
        """
    )

    op.create_table(
        "job_edit_audit",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        # Field names only, never values (design D10).
        sa.Column("changed_fields", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("revision_after", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["job.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_job_edit_audit_job_id"), "job_edit_audit", ["job_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_job_edit_audit_job_id"), table_name="job_edit_audit")
    op.drop_table("job_edit_audit")
    op.execute("DROP TRIGGER IF EXISTS job_status_history_immutable ON job_status_history")
    op.execute("DROP FUNCTION IF EXISTS job_status_history_immutable()")
    op.drop_index("ix_job_status_history_job_created", table_name="job_status_history")
    op.drop_table("job_status_history")
    op.drop_index(op.f("ix_job_skill_job_id"), table_name="job_skill")
    op.drop_table("job_skill")
    op.drop_index(
        "ix_job_open_expiry",
        table_name="job",
        postgresql_where=sa.text("status IN ('Open', 'Paused')"),
    )
    op.drop_index("ix_job_posted_by_created", table_name="job")
    op.drop_index("ix_job_created_id", table_name="job")
    op.drop_table("job")
