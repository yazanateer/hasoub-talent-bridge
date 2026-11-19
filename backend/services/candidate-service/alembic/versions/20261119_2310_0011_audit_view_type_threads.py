"""file view audit type for thread reads (threads)

Revision ID: 0011_audit_view_type_threads
Revises: 0010_thread_timeline_events
Create Date: 2026-11-19 23:10:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0011_audit_view_type_threads"
down_revision: str | None = "0010_thread_timeline_events"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Additive: existing entries and View_Type values are unchanged (5.8).
    op.execute("ALTER TYPE file_view_type ADD VALUE IF NOT EXISTS 'threads'")


def downgrade() -> None:
    # PostgreSQL cannot drop enum values; the value stays on file_view_type unused.
    pass
