"""matching snapshots, results, shortlist

Revision ID: 0004_matching
Revises: 0003_erased_cv_versions
Create Date: 2026-11-11 15:00:00.000000

Hand-written against the models' rendered DDL (no local database to autogenerate
from) and kept in step with them by tests/alembic/test_migrations.py. The
``vector`` extension is owned by the database bootstrap, not by this revision.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0004_matching"
down_revision: str | None = "0003_erased_cv_versions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Must equal app.models.matching_enums.EMBEDDING_COLUMN_DIMENSION.
_EMBEDDING_DIMENSION = 1024

# The types are created explicitly below, so the columns never create them again
# (match_band is used by two tables).
_BAND = postgresql.ENUM(name="match_band", create_type=False)
_TASK_KIND = postgresql.ENUM(name="match_task_kind", create_type=False)
_TASK_STATUS = postgresql.ENUM(name="match_task_status", create_type=False)


def upgrade() -> None:
    op.execute("CREATE TYPE match_band AS ENUM ('Recommended', 'Possible_Fit', 'Stretch')")
    op.execute(
        "CREATE TYPE match_task_kind AS ENUM "
        "('candidate_changed', 'job_changed', 'pair', 'reconcile', 'timeline_retry')"
    )
    op.execute("CREATE TYPE match_task_status AS ENUM ('queued', 'processing', 'done', 'failed')")

    op.create_table(
        "candidate_snapshot",
        sa.Column("record_id", sa.String(length=64), nullable=False),
        sa.Column("account_identifier", sa.String(length=64), nullable=False),
        sa.Column("lifecycle_state", sa.String(length=32), nullable=False),
        sa.Column("eligible", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("facts_version_id", sa.String(length=64), nullable=True),
        sa.Column("profile", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "facts",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "skills",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column("location_norm", sa.String(length=100), nullable=True),
        sa.Column("years_experience", sa.Integer(), nullable=True),
        sa.Column("search_text", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column(
            "search_tsv",
            postgresql.TSVECTOR(),
            sa.Computed("to_tsvector('simple', search_text)", persisted=True),
            nullable=False,
        ),
        sa.Column("embedding", Vector(_EMBEDDING_DIMENSION), nullable=False),
        sa.Column(
            "notes_fingerprint",
            sa.String(length=64),
            server_default=sa.text("'none'"),
            nullable=False,
        ),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("record_id"),
    )
    op.create_index(
        "ix_candidate_snapshot_search_tsv",
        "candidate_snapshot",
        ["search_tsv"],
        unique=False,
        postgresql_using="gin",
    )
    op.create_index(
        "ix_candidate_snapshot_skills",
        "candidate_snapshot",
        ["skills"],
        unique=False,
        postgresql_using="gin",
    )
    op.create_index(
        op.f("ix_candidate_snapshot_account_identifier"),
        "candidate_snapshot",
        ["account_identifier"],
        unique=False,
    )

    op.create_table(
        "job_snapshot",
        sa.Column("job_id", sa.String(length=64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("company_name", sa.String(length=300), nullable=False),
        sa.Column("location", sa.String(length=200), nullable=True),
        sa.Column("remote", sa.String(length=32), nullable=True),
        sa.Column("employment_type", sa.String(length=32), nullable=True),
        sa.Column("seniority", sa.String(length=32), nullable=True),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column(
            "required_skills",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column(
            "nice_to_have_skills",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column("embedding", Vector(_EMBEDDING_DIMENSION), nullable=False),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("job_id"),
    )
    op.create_index(op.f("ix_job_snapshot_status"), "job_snapshot", ["status"], unique=False)

    op.create_table(
        "match_result",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("record_id", sa.String(length=64), nullable=False),
        sa.Column("job_id", sa.String(length=64), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("band", _BAND, nullable=False),
        sa.Column("explanation", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("components", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("facts_version_id", sa.String(length=64), nullable=False),
        sa.Column("job_version", sa.Integer(), nullable=False),
        sa.Column("notes_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("stale", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("failure_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.CheckConstraint("score BETWEEN 0 AND 100", name="ck_match_result_score_range"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("record_id", "job_id"),
    )
    op.create_index("ix_match_result_job_score", "match_result", ["job_id", "score"], unique=False)
    op.create_index(op.f("ix_match_result_record_id"), "match_result", ["record_id"], unique=False)

    op.create_table(
        "cv_guidance",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("record_id", sa.String(length=64), nullable=False),
        sa.Column("job_id", sa.String(length=64), nullable=True),
        sa.Column("items", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("facts_version_id", sa.String(length=64), nullable=False),
        sa.Column("job_version", sa.Integer(), nullable=True),
        sa.Column("stale", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("record_id", "job_id", postgresql_nulls_not_distinct=True),
    )
    op.create_index(op.f("ix_cv_guidance_record_id"), "cv_guidance", ["record_id"], unique=False)

    op.create_table(
        "job_shortlist",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.String(length=64), nullable=False),
        sa.Column("record_id", sa.String(length=64), nullable=False),
        sa.Column("actor_account_identifier", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("job_id", "record_id"),
    )
    op.create_index(op.f("ix_job_shortlist_job_id"), "job_shortlist", ["job_id"], unique=False)

    op.create_table(
        "override_log",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.String(length=64), nullable=False),
        sa.Column("record_id", sa.String(length=64), nullable=False),
        sa.Column("actor_account_identifier", sa.String(length=64), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("band", _BAND, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_override_log_job_id"), "override_log", ["job_id"], unique=False)
    op.create_index(op.f("ix_override_log_record_id"), "override_log", ["record_id"], unique=False)

    op.create_table(
        "match_task",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kind", _TASK_KIND, nullable=False),
        sa.Column("record_id", sa.String(length=64), nullable=True),
        sa.Column("job_id", sa.String(length=64), nullable=True),
        sa.Column("status", _TASK_STATUS, nullable=False),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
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
    # At most one pending task per target; null targets collide too (7.7).
    op.create_index(
        "uq_match_task_pending",
        "match_task",
        ["kind", "record_id", "job_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('queued', 'processing')"),
        postgresql_nulls_not_distinct=True,
    )
    op.create_index(op.f("ix_match_task_status"), "match_task", ["status"], unique=False)

    op.create_table(
        "model_invocation",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("purpose", sa.String(length=32), nullable=False),
        sa.Column("input_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("outcome", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_model_invocation_created_at"), "model_invocation", ["created_at"], unique=False
    )
    op.create_index(
        op.f("ix_model_invocation_purpose"), "model_invocation", ["purpose"], unique=False
    )


def downgrade() -> None:
    op.drop_table("model_invocation")
    op.drop_table("match_task")
    op.drop_table("override_log")
    op.drop_table("job_shortlist")
    op.drop_table("cv_guidance")
    op.drop_table("match_result")
    op.drop_table("job_snapshot")
    op.drop_table("candidate_snapshot")
    op.execute("DROP TYPE match_task_status")
    op.execute("DROP TYPE match_task_kind")
    op.execute("DROP TYPE match_band")
