import os
import subprocess
import sys
from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.conftest import requires_db

SERVICE_DIR = Path(__file__).resolve().parents[2]


def test_revisions_form_one_linear_chain() -> None:
    # cv-upload-and-parsing, transactional-email, one-on-one-scheduling,
    # candidate-file-and-admin-notes and matching-and-scoring each add a revision;
    # they must chain one after the other, never fork into two heads.
    script = ScriptDirectory.from_config(Config(str(SERVICE_DIR / "alembic.ini")))
    chain = [rev.revision for rev in script.walk_revisions()]
    assert script.get_heads() == ["0012_deletion_downstream_account"]
    assert chain == [
        "0012_deletion_downstream_account",
        "0011_audit_view_type_threads",
        "0010_thread_timeline_events",
        "0009_thread_notification_state",
        "0008_candidate_threads",
        "0007_match_override_event",
        "0006_candidate_file_tables",
        "0005_one_on_one_scheduling",
        "0004_email_delivery",
        "0003_cv_upload",
        "0002_candidate_registration",
        "0001_foundation",
    ]


@pytest.mark.integration
@requires_db
async def test_alembic_upgrade_head_applies_latest_revision() -> None:
    database_url = os.environ["DATABASE_URL"]

    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=SERVICE_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr

    engine = create_async_engine(database_url)
    try:
        async with engine.connect() as connection:
            version = await connection.scalar(text("SELECT version_num FROM alembic_version"))
    finally:
        await engine.dispose()

    assert version == "0012_deletion_downstream_account"
