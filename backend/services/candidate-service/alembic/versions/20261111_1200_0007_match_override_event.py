"""timeline event type for the matching override (matching-and-scoring)

Revision ID: 0007_match_override_event
Revises: 0006_candidate_file_tables
Create Date: 2026-11-11 12:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0007_match_override_event"
down_revision: str | None = "0006_candidate_file_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# New TimelineEventType member; autogenerate does not detect added enum values.
_MATCH_EVENT_TYPES = ("match_override_recommended",)


def upgrade() -> None:
    for value in _MATCH_EVENT_TYPES:
        op.execute(f"ALTER TYPE candidate_timeline_event_type ADD VALUE IF NOT EXISTS '{value}'")


def downgrade() -> None:
    # PostgreSQL cannot drop enum values; the value stays on
    # candidate_timeline_event_type unused, and re-upgrading skips it (IF NOT EXISTS).
    pass
