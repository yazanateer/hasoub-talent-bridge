"""email delivery table for thread notifications (threads)

Revision ID: 0005_email_delivery
Revises: 0004_thread_notification
Create Date: 2026-11-19 22:16:12.814615

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0005_email_delivery"
down_revision: str | None = "0004_thread_notification"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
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


def downgrade() -> None:
    op.drop_index(op.f("ix_email_delivery_idempotency_key"), table_name="email_delivery")
    op.drop_table("email_delivery")
    # Autogenerate does not drop the PostgreSQL enum type created with the table.
    sa.Enum(name="email_delivery_status").drop(op.get_bind(), checkfirst=True)
