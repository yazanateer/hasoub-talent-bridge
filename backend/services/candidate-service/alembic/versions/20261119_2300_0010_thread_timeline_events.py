"""timeline event types for candidate thread activity (threads)

Revision ID: 0010_thread_timeline_events
Revises: 0009_thread_notification_state
Create Date: 2026-11-19 23:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0010_thread_timeline_events"
down_revision: str | None = "0009_thread_notification_state"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# New TimelineEventType members; autogenerate does not detect added enum values.
_THREAD_EVENT_TYPES = ("Thread_Started", "Thread_Message_Posted")


def upgrade() -> None:
    for value in _THREAD_EVENT_TYPES:
        op.execute(f"ALTER TYPE candidate_timeline_event_type ADD VALUE IF NOT EXISTS '{value}'")


def downgrade() -> None:
    # PostgreSQL cannot drop enum values; the values stay on
    # candidate_timeline_event_type unused, and re-upgrading skips them (IF NOT EXISTS).
    pass
