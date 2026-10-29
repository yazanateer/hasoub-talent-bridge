"""account preferred_locale

Revision ID: 0003_account_preferred_locale
Revises: 0002_auth_and_roles
Create Date: 2026-10-29 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003_account_preferred_locale"
down_revision: str | None = "0002_auth_and_roles"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Additive: existing accounts get the Default_Locale `en` from the server default.
    op.add_column(
        "account",
        sa.Column("preferred_locale", sa.String(length=2), server_default="en", nullable=False),
    )
    op.create_check_constraint(
        "ck_account_preferred_locale", "account", "preferred_locale IN ('en', 'ar', 'he')"
    )


def downgrade() -> None:
    op.drop_constraint("ck_account_preferred_locale", "account", type_="check")
    op.drop_column("account", "preferred_locale")
