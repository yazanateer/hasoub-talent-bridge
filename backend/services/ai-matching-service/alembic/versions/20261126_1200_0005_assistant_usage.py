"""assistant usage counts

Revision ID: 0005_assistant_usage
Revises: 0004_matching
Create Date: 2026-11-26 12:00:00.000000

Hand-written against the model's rendered DDL, like 0004, and kept in step with it
by tests/alembic/test_migrations.py. Counts only; no text (ai-help-assistant 6.4).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0005_assistant_usage"
down_revision: str | None = "0004_matching"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "assistant_usage",
        sa.Column("account_identifier", sa.String(length=64), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("account_identifier", "day"),
    )


def downgrade() -> None:
    op.drop_table("assistant_usage")
