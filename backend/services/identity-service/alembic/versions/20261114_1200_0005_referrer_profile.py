"""referrer profile

Revision ID: 0005_referrer_profile
Revises: 0004_email_delivery
Create Date: 2026-11-14 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0005_referrer_profile"
down_revision: str | None = "0004_email_delivery"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "referrer_profile",
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("company_name", sa.String(length=200), nullable=False),
        sa.Column("job_title", sa.String(length=150), nullable=False),
        sa.Column("profile_url", sa.String(length=2048), nullable=True),
        # Plain varchar guarded by a check constraint; no PostgreSQL enum type.
        sa.Column("approval_state", sa.String(length=20), nullable=False),
        sa.Column("decline_message", sa.Text(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decided_by", sa.Uuid(), nullable=True),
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
        sa.CheckConstraint(
            "approval_state IN ('Pending_Approval', 'Approved', 'Declined')",
            name="ck_referrer_profile_approval_state",
        ),
        sa.CheckConstraint(
            "decline_message IS NULL OR approval_state = 'Declined'",
            name="ck_referrer_profile_decline_message",
        ),
        sa.ForeignKeyConstraint(["account_id"], ["account.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("account_id"),
    )
    op.create_index(
        "ix_referrer_profile_state_created",
        "referrer_profile",
        ["approval_state", "created_at", "account_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_referrer_profile_state_created", table_name="referrer_profile")
    op.drop_table("referrer_profile")
