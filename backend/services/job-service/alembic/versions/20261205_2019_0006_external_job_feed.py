"""external job feed

Revision ID: 0006_external_job_feed
Revises: 0005_email_delivery
Create Date: 2026-12-05 20:19:13.140140

Creates the External_Job_Feed tables (external-job-feed): companies, sources,
source approvals and audit, ingestion runs and source runs, external jobs and
their versions, duplicate flags, and the review and presence histories.
Enumerated columns are plain varchars guarded by named check constraints; no
PostgreSQL enum type is created, so downgrade has none to drop. The review,
presence and source-audit histories are append-only: their *_immutable triggers
reject UPDATE and DELETE (Requirement 21.4). pg_trgm backs the description
similarity of duplicate detection (Requirement 12.2).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0006_external_job_feed"
down_revision: str | None = "0005_email_delivery"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_IMMUTABLE_TABLES = (
    "external_job_review_history",
    "external_job_presence_history",
    "external_source_audit",
)


def upgrade() -> None:
    # Trusted extension (PostgreSQL 13+): the database owner may create it.
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.create_table(
        "external_company",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("display_name", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("display_name <> ''", name="ck_external_company_display_name"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "ingestion_run",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("trigger", sa.String(length=10), nullable=False),
        sa.Column("started_by", sa.Uuid(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("outcome", sa.String(length=10), nullable=True),
        sa.CheckConstraint(
            "outcome IS NULL OR outcome IN ('succeeded', 'partial', 'failed')",
            name="ck_ingestion_run_outcome",
        ),
        sa.CheckConstraint(
            "trigger = 'manual' OR started_by IS NULL", name="ck_ingestion_run_started_by"
        ),
        sa.CheckConstraint("trigger IN ('scheduled', 'manual')", name="ck_ingestion_run_trigger"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_ingestion_run_started",
        "ingestion_run",
        [sa.literal_column("started_at DESC"), sa.literal_column("id DESC")],
        unique=False,
    )
    op.create_table(
        "external_source",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("external_company_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=16), nullable=False),
        sa.Column("source_identifier", sa.String(length=500), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("min_interval_hours", sa.Float(), nullable=False),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "provider IN ('greenhouse', 'lever', 'ashby', 'workable', 'structured_page', "
            "'fixture')",
            name="ck_external_source_provider",
        ),
        sa.CheckConstraint("source_identifier <> ''", name="ck_external_source_identifier"),
        sa.CheckConstraint("min_interval_hours >= 0", name="ck_external_source_min_interval"),
        sa.CheckConstraint(
            "removed_at IS NULL OR NOT enabled", name="ck_external_source_removed_not_enabled"
        ),
        sa.ForeignKeyConstraint(
            ["external_company_id"],
            ["external_company.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "provider", "source_identifier", name="uq_external_source_provider_identifier"
        ),
    )
    op.create_index(
        op.f("ix_external_source_external_company_id"),
        "external_source",
        ["external_company_id"],
        unique=False,
    )
    op.create_table(
        "external_job",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("external_source_id", sa.Uuid(), nullable=False),
        sa.Column("external_company_id", sa.Uuid(), nullable=False),
        sa.Column("provider_job_key", sa.String(length=512), nullable=False),
        sa.Column("presence", sa.String(length=8), nullable=False),
        sa.Column("missing_streak", sa.Integer(), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("linked_job_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "presence IN ('Listed', 'Missing', 'Expired')", name="ck_external_job_presence"
        ),
        sa.CheckConstraint("missing_streak >= 0", name="ck_external_job_missing_streak"),
        sa.ForeignKeyConstraint(
            ["external_company_id"],
            ["external_company.id"],
        ),
        sa.ForeignKeyConstraint(
            ["external_source_id"],
            ["external_source.id"],
        ),
        sa.ForeignKeyConstraint(
            ["linked_job_id"],
            ["job.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "external_source_id", "provider_job_key", name="uq_external_job_source_key"
        ),
    )
    op.create_index(
        op.f("ix_external_job_external_company_id"),
        "external_job",
        ["external_company_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_external_job_linked_job_id"), "external_job", ["linked_job_id"], unique=False
    )
    op.create_table(
        "external_source_audit",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("external_source_id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(length=8), nullable=False),
        sa.Column("changed_fields", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "action IN ('create', 'edit', 'approve', 'disable', 'enable', 'remove')",
            name="ck_external_source_audit_action",
        ),
        sa.ForeignKeyConstraint(
            ["external_source_id"],
            ["external_source.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_external_source_audit_source",
        "external_source_audit",
        ["external_source_id", "created_at", "id"],
        unique=False,
    )
    op.create_table(
        "source_approval",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("external_source_id", sa.Uuid(), nullable=False),
        sa.Column("approved_by", sa.Uuid(), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("btrim(note) <> ''", name="ck_source_approval_note"),
        sa.ForeignKeyConstraint(
            ["external_source_id"],
            ["external_source.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_source_approval_external_source_id"),
        "source_approval",
        ["external_source_id"],
        unique=False,
    )
    op.create_table(
        "source_run",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("ingestion_run_id", sa.Uuid(), nullable=False),
        sa.Column("external_source_id", sa.Uuid(), nullable=False),
        sa.Column("outcome", sa.String(length=24), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("fetched", sa.Integer(), nullable=False),
        sa.Column("malformed", sa.Integer(), nullable=False),
        sa.Column("new", sa.Integer(), nullable=False),
        sa.Column("changed", sa.Integer(), nullable=False),
        sa.Column("unchanged", sa.Integer(), nullable=False),
        sa.Column("pending_review", sa.Integer(), nullable=False),
        sa.Column("missing", sa.Integer(), nullable=False),
        sa.Column("expired", sa.Integer(), nullable=False),
        sa.Column("error_category", sa.String(length=40), nullable=True),
        sa.Column("error_message", sa.String(length=200), nullable=True),
        sa.CheckConstraint(
            "outcome IN ('succeeded', 'failed', 'skipped_not_approved', 'blocked_url', "
            "'blocked_by_robots', 'rate_limited', 'access_denied', 'malformed_response', "
            "'suspicious')",
            name="ck_source_run_outcome",
        ),
        sa.CheckConstraint(
            "fetched >= 0 AND malformed >= 0 AND new >= 0 AND changed >= 0 AND unchanged >= 0 "
            "AND pending_review >= 0 AND missing >= 0 AND expired >= 0",
            name="ck_source_run_counts",
        ),
        sa.ForeignKeyConstraint(
            ["external_source_id"],
            ["external_source.id"],
        ),
        sa.ForeignKeyConstraint(
            ["ingestion_run_id"],
            ["ingestion_run.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_source_run_ingestion_run", "source_run", ["ingestion_run_id"], unique=False)
    op.create_index(
        "ix_source_run_source_started",
        "source_run",
        ["external_source_id", "started_at"],
        unique=False,
    )
    op.create_table(
        "external_job_presence_history",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("external_job_id", sa.Uuid(), nullable=False),
        sa.Column("from_presence", sa.String(length=8), nullable=True),
        sa.Column("to_presence", sa.String(length=8), nullable=False),
        sa.Column("ingestion_run_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "from_presence IS NULL OR from_presence IN ('Listed', 'Missing', 'Expired')",
            name="ck_external_job_presence_history_from",
        ),
        sa.CheckConstraint(
            "to_presence IN ('Listed', 'Missing', 'Expired')",
            name="ck_external_job_presence_history_to",
        ),
        sa.ForeignKeyConstraint(
            ["external_job_id"],
            ["external_job.id"],
        ),
        sa.ForeignKeyConstraint(
            ["ingestion_run_id"],
            ["ingestion_run.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_external_job_presence_history_job",
        "external_job_presence_history",
        ["external_job_id", "created_at", "id"],
        unique=False,
    )
    op.create_table(
        "external_job_version",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("external_job_id", sa.Uuid(), nullable=False),
        sa.Column("ingestion_run_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("location_text", sa.String(length=500), nullable=False),
        sa.Column("canonical_source_url", sa.String(length=2048), nullable=False),
        sa.Column("apply_url", sa.String(length=2048), nullable=True),
        sa.Column("posted_at", sa.Date(), nullable=True),
        sa.Column("updated_at_source", sa.Date(), nullable=True),
        sa.Column("source_content", sa.Text(), nullable=True),
        sa.Column(
            "source_content_truncated",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("normalization_status", sa.String(length=10), nullable=False),
        sa.Column("normalization_attempts", sa.Integer(), nullable=False),
        sa.Column("normalized_job", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("review_status", sa.String(length=14), nullable=False),
        sa.Column("review_kind", sa.String(length=18), nullable=True),
        sa.Column("presence", sa.String(length=8), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "normalization_status IN ('Pending', 'Normalized', 'Failed')",
            name="ck_external_job_version_normalization_status",
        ),
        sa.CheckConstraint(
            "presence IN ('Listed', 'Missing', 'Expired')", name="ck_external_job_version_presence"
        ),
        sa.CheckConstraint(
            "review_kind IS NULL OR review_kind IN ('new', 'change', 'change_of_rejected')",
            name="ck_external_job_version_review_kind",
        ),
        sa.CheckConstraint(
            "review_status IN ('Pending_Review', 'Approved', 'Rejected')",
            name="ck_external_job_version_review_status",
        ),
        sa.CheckConstraint(
            "normalization_attempts >= 0", name="ck_external_job_version_normalization_attempts"
        ),
        sa.ForeignKeyConstraint(
            ["external_job_id"],
            ["external_job.id"],
        ),
        sa.ForeignKeyConstraint(
            ["ingestion_run_id"],
            ["ingestion_run.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_external_job_version_job_created",
        "external_job_version",
        ["external_job_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_review_queue",
        "external_job_version",
        ["review_status", "presence"],
        unique=False,
        postgresql_where=sa.text("review_status = 'Pending_Review'"),
    )
    op.create_table(
        "duplicate_flag",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("external_job_version_id", sa.Uuid(), nullable=False),
        sa.Column("strength", sa.String(length=8), nullable=False),
        sa.Column("other_kind", sa.String(length=12), nullable=False),
        sa.Column("other_id", sa.Uuid(), nullable=False),
        sa.Column("signals", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("confirmed_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "other_kind IN ('external_job', 'job')", name="ck_duplicate_flag_other_kind"
        ),
        sa.CheckConstraint("strength IN ('strong', 'possible')", name="ck_duplicate_flag_strength"),
        sa.ForeignKeyConstraint(
            ["external_job_version_id"],
            ["external_job_version.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_duplicate_flag_external_job_version_id"),
        "duplicate_flag",
        ["external_job_version_id"],
        unique=False,
    )
    op.create_table(
        "external_job_review_history",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("external_job_version_id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("from_status", sa.String(length=14), nullable=True),
        sa.Column("to_status", sa.String(length=14), nullable=False),
        sa.Column("reason_code", sa.String(length=12), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("changed_fields", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "from_status IS NULL OR from_status IN ('Pending_Review', 'Approved', 'Rejected')",
            name="ck_external_job_review_history_from_status",
        ),
        sa.CheckConstraint(
            "reason_code IS NULL OR reason_code IN "
            "('not_relevant', 'duplicate', 'low_quality', 'other')",
            name="ck_external_job_review_history_reason_code",
        ),
        sa.CheckConstraint(
            "to_status IN ('Pending_Review', 'Approved', 'Rejected')",
            name="ck_external_job_review_history_to_status",
        ),
        sa.ForeignKeyConstraint(
            ["external_job_version_id"],
            ["external_job_version.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_external_job_review_history_version",
        "external_job_review_history",
        ["external_job_version_id", "created_at", "id"],
        unique=False,
    )
    for table in _IMMUTABLE_TABLES:
        op.execute(
            f"""
            CREATE FUNCTION {table}_immutable() RETURNS trigger
            LANGUAGE plpgsql AS $$
            BEGIN
                RAISE EXCEPTION '{table} is append-only';
            END;
            $$
            """
        )
        op.execute(
            f"""
            CREATE TRIGGER {table}_immutable
            BEFORE UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION {table}_immutable()
            """
        )


def downgrade() -> None:
    for table in _IMMUTABLE_TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS {table}_immutable ON {table}")
        op.execute(f"DROP FUNCTION IF EXISTS {table}_immutable()")
    op.drop_index(
        "ix_external_job_review_history_version", table_name="external_job_review_history"
    )
    op.drop_table("external_job_review_history")
    op.drop_index(op.f("ix_duplicate_flag_external_job_version_id"), table_name="duplicate_flag")
    op.drop_table("duplicate_flag")
    op.drop_index(
        "ix_review_queue",
        table_name="external_job_version",
        postgresql_where=sa.text("review_status = 'Pending_Review'"),
    )
    op.drop_index("ix_external_job_version_job_created", table_name="external_job_version")
    op.drop_table("external_job_version")
    op.drop_index(
        "ix_external_job_presence_history_job", table_name="external_job_presence_history"
    )
    op.drop_table("external_job_presence_history")
    op.drop_index("ix_source_run_source_started", table_name="source_run")
    op.drop_index("ix_source_run_ingestion_run", table_name="source_run")
    op.drop_table("source_run")
    op.drop_index(op.f("ix_source_approval_external_source_id"), table_name="source_approval")
    op.drop_table("source_approval")
    op.drop_index("ix_external_source_audit_source", table_name="external_source_audit")
    op.drop_table("external_source_audit")
    op.drop_index(op.f("ix_external_job_linked_job_id"), table_name="external_job")
    op.drop_index(op.f("ix_external_job_external_company_id"), table_name="external_job")
    op.drop_table("external_job")
    op.drop_index(op.f("ix_external_source_external_company_id"), table_name="external_source")
    op.drop_table("external_source")
    op.drop_index("ix_ingestion_run_started", table_name="ingestion_run")
    op.drop_table("ingestion_run")
    op.drop_table("external_company")
    # pg_trgm is left installed: other revisions or extensions may use it, and
    # dropping it would fail or break them.
