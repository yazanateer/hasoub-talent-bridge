"""deletion request keeps the account for the downstream erasure (job-alerts 1.2)

Revision ID: 0012_deletion_downstream_account
Revises: 0011_audit_view_type_threads
Create Date: 2026-11-28 16:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0012_deletion_downstream_account"
down_revision: str | None = "0011_audit_view_type_threads"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Additive and nullable: open requests from before keep working without it.
    op.add_column(
        "deletion_request",
        sa.Column("downstream_account_identifier", sa.String(length=64), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("deletion_request", "downstream_account_identifier")
