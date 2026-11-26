import os
import subprocess
import sys
from pathlib import Path
from typing import Any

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

    assert version == "0006_skill_insights"


@pytest.mark.integration
@requires_db
async def test_matching_revision_creates_the_vector_and_generated_columns() -> None:
    result = _alembic("upgrade", "head")
    assert result.returncode == 0, result.stderr

    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.connect() as connection:
            rows = await connection.execute(
                text(
                    "SELECT column_name, udt_name, is_generated FROM information_schema.columns "
                    "WHERE table_name = 'candidate_snapshot' "
                    "AND column_name IN ('embedding', 'search_tsv')"
                )
            )
            columns = {row.column_name: (row.udt_name, row.is_generated) for row in rows}
            pending_index = await connection.scalar(
                text("SELECT indexdef FROM pg_indexes WHERE indexname = 'uq_match_task_pending'")
            )
    finally:
        await engine.dispose()

    assert columns["embedding"] == ("vector", "NEVER")
    assert columns["search_tsv"] == ("tsvector", "ALWAYS")
    assert pending_index is not None and "NULLS NOT DISTINCT" in pending_index


# --- matching-and-scoring: 0004_matching, checked without a database -----------

MATCHING_TABLES = (
    "candidate_snapshot",
    "job_snapshot",
    "match_result",
    "cv_guidance",
    "job_shortlist",
    "override_log",
    "match_task",
    "model_invocation",
)
MATCHING_TYPES = ("match_band", "match_task_kind", "match_task_status")


def _statements(sql: str) -> list[str]:
    # Alembic's offline output interleaves "-- Running upgrade ..." comment lines.
    code = "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))
    return [" ".join(part.split()) for part in code.split(";") if part.strip()]


def _table_lines(statement: str) -> tuple[str, frozenset[str]]:
    """A CREATE TABLE as (name, set of column and constraint lines), order-free."""
    head, body = statement.split("(", 1)
    name = head.split()[-1]
    body = body.rsplit(")", 1)[0]
    # Split on top-level commas only; types and constraints contain nested ones.
    lines: list[str] = []
    depth = 0
    current = ""
    for char in body:
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        if char == "," and depth == 0:
            lines.append(current.strip())
            current = ""
        else:
            current += char
    lines.append(current.strip())
    return name, frozenset(line for line in lines if line)


def _matching_ddl(statements: list[str]) -> tuple[dict[str, frozenset[str]], set[str], set[str]]:
    tables: dict[str, frozenset[str]] = {}
    indexes: set[str] = set()
    types: dict[str, str] = {}
    for statement in statements:
        if statement.startswith("CREATE TABLE"):
            name, lines = _table_lines(statement)
            if name in MATCHING_TABLES:
                tables[name] = lines
        elif statement.startswith(("CREATE INDEX", "CREATE UNIQUE INDEX")):
            table = statement.split(" ON ", 1)[1].split()[0]
            if table in MATCHING_TABLES:
                indexes.add(statement)
        elif statement.startswith("CREATE TYPE") and statement.split()[2] in MATCHING_TYPES:
            types[statement.split()[2]] = statement
        elif statement.startswith("ALTER TYPE") and " ADD VALUE " in statement:
            # A later revision extends an enum (0006 adds 'insights_refresh'): fold the
            # value into the CREATE TYPE, as the models render the whole type at once.
            name = statement.split()[2]
            value = statement.rsplit(" ", 1)[1]
            if name in types:
                types[name] = types[name][:-1] + f", {value})"
    return tables, indexes, set(types.values())


def _model_ddl() -> list[str]:
    from sqlalchemy import create_mock_engine

    from app import models  # noqa: F401  (registers every table)
    from app.db.base import Base

    rendered: list[str] = []

    def dump(sql: Any, *_: Any, **__: Any) -> None:
        rendered.append(str(sql.compile(dialect=engine.dialect)))

    engine = create_mock_engine("postgresql+psycopg2://", dump)
    Base.metadata.create_all(
        engine, tables=[Base.metadata.tables[name] for name in MATCHING_TABLES], checkfirst=False
    )
    return _statements(";".join(rendered))


def _migration_sql() -> str:
    # Up to head, so enum values added by later revisions are compared too.
    result = _alembic(
        "upgrade",
        "0003_erased_cv_versions:head",
        "--sql",
        env={**os.environ, "DATABASE_URL": DUMMY_DATABASE_URL},
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_skill_insights_revision_is_the_single_head() -> None:
    result = _alembic("heads", env={**os.environ, "DATABASE_URL": DUMMY_DATABASE_URL})

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "0006_skill_insights (head)"


def test_assistant_usage_revision_stores_counts_only() -> None:
    # ai-help-assistant 6.4: the usage table holds an account, a day and a count;
    # no Question or Answer text can ever land in it.
    result = _alembic(
        "upgrade",
        "0004_matching:0005_assistant_usage",
        "--sql",
        env={**os.environ, "DATABASE_URL": DUMMY_DATABASE_URL},
    )
    assert result.returncode == 0, result.stderr
    sql = result.stdout
    assert "CREATE TABLE assistant_usage" in sql
    for word in ("question", "answer", "text"):
        assert word not in sql.lower().split("create table assistant_usage", 1)[1].split(");")[0]


def test_matching_revision_creates_no_extension() -> None:
    sql = _migration_sql()

    assert "0004_matching" in sql
    assert "EXTENSION" not in sql.upper()


def test_matching_revision_matches_the_models_exactly() -> None:
    """The hand-written revision and the ORM models describe the same schema.

    There is no local database to autogenerate against, so every column, default,
    constraint, index and enum type of the eight matching tables is compared
    between the models' rendered DDL and the revision's offline SQL.
    """
    model_tables, model_indexes, model_types = _matching_ddl(_model_ddl())
    migration_tables, migration_indexes, migration_types = _matching_ddl(
        _statements(_migration_sql())
    )

    assert set(model_tables) == set(MATCHING_TABLES)
    for name in MATCHING_TABLES:
        assert migration_tables[name] == model_tables[name], name
    assert migration_indexes == model_indexes
    assert migration_types == model_types


def test_matching_revision_special_columns_render_as_designed() -> None:
    sql = " ".join(_migration_sql().split())

    assert "embedding VECTOR(1024) NOT NULL" in sql
    assert (
        "search_tsv TSVECTOR GENERATED ALWAYS AS (to_tsvector('simple', search_text)) STORED" in sql
    )
    assert "ON candidate_snapshot USING gin (skills)" in sql
    assert "ON candidate_snapshot USING gin (search_tsv)" in sql
    assert "CONSTRAINT ck_match_result_score_range CHECK (score BETWEEN 0 AND 100)" in sql
    assert "UNIQUE NULLS NOT DISTINCT (record_id, job_id)" in sql
    assert (
        "CREATE UNIQUE INDEX uq_match_task_pending ON match_task (kind, record_id, job_id) "
        "NULLS NOT DISTINCT WHERE status IN ('queued', 'processing')" in sql
    )


def test_matching_revision_downgrade_drops_everything_it_created() -> None:
    result = _alembic(
        "downgrade",
        "0004_matching:0003_erased_cv_versions",
        "--sql",
        env={**os.environ, "DATABASE_URL": DUMMY_DATABASE_URL},
    )

    assert result.returncode == 0, result.stderr
    for table in MATCHING_TABLES:
        assert f"DROP TABLE {table}" in result.stdout
    for type_name in MATCHING_TYPES:
        assert f"DROP TYPE {type_name}" in result.stdout
