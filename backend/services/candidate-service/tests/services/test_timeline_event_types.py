"""TimelineEventType covers the matching override event (matching-and-scoring 1.2)."""

import os
import subprocess
import sys
from pathlib import Path

from app.models.enums import TimelineEventType

SERVICE_DIR = Path(__file__).resolve().parents[2]
DUMMY_DATABASE_URL = "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy"


def test_match_override_event_type_exists() -> None:
    assert TimelineEventType.MATCH_OVERRIDE_RECOMMENDED.value == "match_override_recommended"
    assert TimelineEventType("match_override_recommended") is (
        TimelineEventType.MATCH_OVERRIDE_RECOMMENDED
    )


def test_every_event_type_is_added_to_the_database_enum() -> None:
    # The column is a native PostgreSQL enum, so each member must appear either in the
    # CREATE TYPE of revision 0002 or in a later ALTER TYPE ... ADD VALUE. Render the
    # whole upgrade offline (no connection) and check every member is present.
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head", "--sql"],
        cwd=SERVICE_DIR,
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "DATABASE_URL": DUMMY_DATABASE_URL},
    )
    assert result.returncode == 0, result.stderr
    assert "0007_match_override_event" in result.stdout
    for member in TimelineEventType:
        assert f"'{member.value}'" in result.stdout, member
