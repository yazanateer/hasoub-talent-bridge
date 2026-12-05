import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.conftest import requires_db

SERVICE_DIR = Path(__file__).resolve().parents[2]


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

    assert version == "0006_external_job_feed"


_FEED_TABLES = {
    "external_company",
    "external_source",
    "external_source_audit",
    "source_approval",
    "ingestion_run",
    "source_run",
    "external_job",
    "external_job_version",
    "duplicate_flag",
    "external_job_review_history",
    "external_job_presence_history",
}
_FEED_TRIGGERS = {
    "external_job_review_history_immutable",
    "external_job_presence_history_immutable",
    "external_source_audit_immutable",
}


@pytest.mark.integration
@requires_db
async def test_external_job_feed_revision_creates_tables_constraints_and_triggers() -> None:
    """external-job-feed 1.2: the tables, both identity rules and the history guards."""
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=SERVICE_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.connect() as connection:
            tables = set(
                await connection.scalars(
                    text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
                )
            )
            uniques = set(
                await connection.scalars(
                    text("SELECT conname FROM pg_constraint WHERE contype = 'u'")
                )
            )
            triggers = set(
                await connection.scalars(
                    text("SELECT tgname FROM pg_trigger WHERE NOT tgisinternal")
                )
            )
            trgm = await connection.scalar(
                text("SELECT count(*) FROM pg_extension WHERE extname = 'pg_trgm'")
            )
    finally:
        await engine.dispose()

    assert tables >= _FEED_TABLES
    assert {"uq_external_source_provider_identifier", "uq_external_job_source_key"} <= uniques
    assert triggers >= _FEED_TRIGGERS
    assert trgm == 1
