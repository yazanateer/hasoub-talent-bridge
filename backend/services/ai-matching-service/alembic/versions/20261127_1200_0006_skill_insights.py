"""skill-gap-insights: community counts, refresh runs, course links

Revision ID: 0006_skill_insights
Revises: 0005_assistant_usage
Create Date: 2026-11-27 12:00:00.000000

Hand-written against the models' rendered DDL, like 0004 and 0005, and kept in step
with them by tests/alembic/test_migrations.py. Adds the ``insights_refresh`` task
kind (skill-gap-insights 6.2) and the four tables of the design's Data Models.

PostgreSQL cannot drop an enum value, so the downgrade removes any
``insights_refresh`` task and rebuilds ``match_task_kind`` without it.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0006_skill_insights"
down_revision: str | None = "0005_assistant_usage"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KINDS_BEFORE = "('candidate_changed', 'job_changed', 'pair', 'reconcile', 'timeline_retry')"


def upgrade() -> None:
    op.execute("ALTER TYPE match_task_kind ADD VALUE IF NOT EXISTS 'insights_refresh'")

    op.create_table(
        "community_skill_stat",
        sa.Column("skill", sa.String(length=200), nullable=False),
        sa.Column("jobs_required", sa.Integer(), nullable=False),
        sa.Column("jobs_nice_to_have", sa.Integer(), nullable=False),
        sa.Column("candidates_required_gap", sa.Integer(), nullable=False),
        sa.Column("candidates_any_gap", sa.Integer(), nullable=False),
        sa.Column("candidates_have", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("skill"),
        sa.CheckConstraint(
            "jobs_required >= 0 AND jobs_nice_to_have >= 0 AND candidates_required_gap >= 0 "
            "AND candidates_any_gap >= 0 AND candidates_have >= 0",
            name="ck_community_skill_stat_counts",
        ),
    )

    op.create_table(
        "insights_run",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("open_jobs", sa.Integer(), nullable=False),
        sa.Column("eligible_candidates", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_insights_run_computed_at", "insights_run", ["computed_at"])

    op.create_table(
        "course_link",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("skill", sa.String(length=200), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("url", sa.String(length=2048), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor_account_identifier", sa.String(length=64), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_course_link_skill", "course_link", ["skill"])

    op.create_table(
        "course_link_event",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("link_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("skill", sa.String(length=200), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("url", sa.String(length=2048), nullable=False),
        sa.Column("actor_account_identifier", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "action IN ('created', 'updated', 'removed')", name="ck_course_link_event_action"
        ),
    )
    op.create_index("ix_course_link_event_link_id", "course_link_event", ["link_id"])


def downgrade() -> None:
    op.drop_index("ix_course_link_event_link_id", table_name="course_link_event")
    op.drop_table("course_link_event")
    op.drop_index("ix_course_link_skill", table_name="course_link")
    op.drop_table("course_link")
    op.drop_index("ix_insights_run_computed_at", table_name="insights_run")
    op.drop_table("insights_run")
    op.drop_table("community_skill_stat")

    op.execute("DELETE FROM match_task WHERE kind = 'insights_refresh'")
    op.execute("ALTER TYPE match_task_kind RENAME TO match_task_kind_old")
    op.execute(f"CREATE TYPE match_task_kind AS ENUM {_KINDS_BEFORE}")
    op.execute(
        "ALTER TABLE match_task ALTER COLUMN kind TYPE match_task_kind "
        "USING kind::text::match_task_kind"
    )
    op.execute("DROP TYPE match_task_kind_old")
