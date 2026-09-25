"""foundation

Revision ID: 0001_foundation
Revises:
Create Date: 2026-09-24 00:00:00.000000

Intentionally empty. The pgvector ``vector`` extension is not created here: the
local Postgres bootstrap owns it (``ai_matching`` database only) and production
provisioning belongs to infra-baseline.

"""

from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = "0001_foundation"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
