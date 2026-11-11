import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.conftest import requires_db

SERVICE_DIR = Path(__file__).resolve().parents[2]
DUMMY_DATABASE_URL = "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy"


def _alembic(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=SERVICE_DIR,
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )


def test_foundation_revision_does_not_create_vector_extension() -> None:
    # The local Postgres bootstrap owns the pgvector extension, so a live
    # database cannot tell whether the migration created it. Render the upgrade
    # as SQL (offline mode, no connection) and inspect it instead.
    result = _alembic(
        "upgrade", "head", "--sql", env={**os.environ, "DATABASE_URL": DUMMY_DATABASE_URL}
    )

    assert result.returncode == 0, result.stderr
    assert "0001_foundation" in result.stdout
    assert "EXTENSION" not in result.stdout.upper()


@pytest.mark.integration
@requires_db
async def test_alembic_upgrade_head_applies_latest_revision() -> None:
    database_url = os.environ["DATABASE_URL"]

    result = _alembic("upgrade", "head")
    assert result.returncode == 0, result.stderr

    engine = create_async_engine(database_url)
    try:
        async with engine.connect() as connection:
            version = await connection.scalar(text("SELECT version_num FROM alembic_version"))
    finally:
        await engine.dispose()

    assert version == "0003_erased_cv_versions"
