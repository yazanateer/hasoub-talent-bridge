"""google sign-in: linked_identity and google_attempt

Revision ID: 0006_google_sign_in
Revises: 0005_referrer_profile
Create Date: 2026-11-27 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0006_google_sign_in"
down_revision: str | None = "0005_referrer_profile"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The existing account_role type; this revision never creates or drops it.
_ROLE = postgresql.ENUM("HL_Admin", "Candidate", "Referrer", name="account_role", create_type=False)


def upgrade() -> None:
    op.create_table(
        "linked_identity",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=16), nullable=False),
        sa.Column("subject", sa.String(length=255), nullable=False),
        sa.Column(
            "linked_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("provider IN ('google')", name="ck_linked_identity_provider"),
        sa.ForeignKeyConstraint(["account_id"], ["account.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("provider", "subject", name="uq_linked_identity_provider_subject"),
        sa.UniqueConstraint("account_id", "provider", name="uq_linked_identity_account_provider"),
    )
    op.create_table(
        "google_attempt",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("state_hash", sa.String(length=64), nullable=False),
        sa.Column("binding_hash", sa.String(length=64), nullable=False),
        sa.Column("ticket_hash", sa.String(length=64), nullable=True),
        sa.Column("nonce", sa.String(length=64), nullable=True),
        sa.Column("code_verifier", sa.String(length=128), nullable=True),
        sa.Column("intent", sa.String(length=8), nullable=False),
        sa.Column("role", _ROLE, nullable=True),
        sa.Column("account_id", sa.Uuid(), nullable=True),
        sa.Column("return_to", sa.String(length=2048), nullable=True),
        sa.Column("pending_subject", sa.String(length=255), nullable=True),
        sa.Column("pending_email", sa.String(length=254), nullable=True),
        sa.Column("pending_name", sa.String(length=200), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "intent IN ('sign_in', 'sign_up', 'link')", name="ck_google_attempt_intent"
        ),
        sa.CheckConstraint(
            "role IS NULL OR role IN ('Candidate', 'Referrer')", name="ck_google_attempt_role"
        ),
        sa.ForeignKeyConstraint(["account_id"], ["account.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("state_hash"),
        sa.UniqueConstraint("ticket_hash"),
    )
    op.create_index("ix_google_attempt_created_at", "google_attempt", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_google_attempt_created_at", table_name="google_attempt")
    op.drop_table("google_attempt")
    op.drop_table("linked_identity")
