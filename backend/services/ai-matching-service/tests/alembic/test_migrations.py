import os
import subprocess
import sys
import uuid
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

    assert version == "0008_job_alert_email_delivery"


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


def _matching_ddl(
    statements: list[str], names: tuple[str, ...] = MATCHING_TABLES
) -> tuple[dict[str, frozenset[str]], set[str], set[str]]:
    tables: dict[str, frozenset[str]] = {}
    indexes: set[str] = set()
    types: dict[str, str] = {}
    for statement in statements:
        if statement.startswith("CREATE TABLE"):
            name, lines = _table_lines(statement)
            if name in names:
                tables[name] = lines
        elif statement.startswith(("CREATE INDEX", "CREATE UNIQUE INDEX")):
            table = statement.split(" ON ", 1)[1].split()[0]
            if table in names:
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


def _model_ddl(names: tuple[str, ...] = MATCHING_TABLES) -> list[str]:
    from sqlalchemy import create_mock_engine

    from app import models  # noqa: F401  (registers every table)
    from app.db.base import Base

    rendered: list[str] = []

    def dump(sql: Any, *_: Any, **__: Any) -> None:
        rendered.append(str(sql.compile(dialect=engine.dialect)))

    engine = create_mock_engine("postgresql+psycopg2://", dump)
    Base.metadata.create_all(
        engine, tables=[Base.metadata.tables[name] for name in names], checkfirst=False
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


def test_the_latest_revision_is_the_single_head() -> None:
    result = _alembic("heads", env={**os.environ, "DATABASE_URL": DUMMY_DATABASE_URL})

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "0008_job_alert_email_delivery (head)"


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


# --- skill-gap-insights: 0006_skill_insights (task 2.2) -------------------------

INSIGHTS_TABLES = ("community_skill_stat", "insights_run", "course_link", "course_link_event")
INSIGHTS_INDEXES = (
    "ix_insights_run_computed_at",
    "ix_course_link_skill",
    "ix_course_link_event_link_id",
)
KINDS_BEFORE_INSIGHTS = {"candidate_changed", "job_changed", "pair", "reconcile", "timeline_retry"}


def _insights_sql(*revisions: str) -> str:
    result = _alembic(*revisions, "--sql", env={**os.environ, "DATABASE_URL": DUMMY_DATABASE_URL})
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_skill_insights_revision_matches_the_models_exactly() -> None:
    model_tables, model_indexes, _ = _matching_ddl(_model_ddl(INSIGHTS_TABLES), INSIGHTS_TABLES)
    migration_tables, migration_indexes, _ = _matching_ddl(
        _statements(_insights_sql("upgrade", "0005_assistant_usage:0006_skill_insights")),
        INSIGHTS_TABLES,
    )

    assert set(model_tables) == set(INSIGHTS_TABLES)
    for name in INSIGHTS_TABLES:
        assert migration_tables[name] == model_tables[name], name
    assert migration_indexes == model_indexes
    assert {index.split()[2] for index in migration_indexes} == set(INSIGHTS_INDEXES)


def test_skill_insights_revision_adds_the_refresh_task_kind_only() -> None:
    statements = _statements(_insights_sql("upgrade", "0005_assistant_usage:0006_skill_insights"))
    altered = [statement for statement in statements if statement.startswith("ALTER TYPE")]

    assert altered == ["ALTER TYPE match_task_kind ADD VALUE IF NOT EXISTS 'insights_refresh'"]
    assert not any(statement.startswith("DROP") for statement in statements)


def test_skill_insights_course_link_history_has_no_foreign_key() -> None:
    # 5.5: the history outlives a removed link, so nothing ties it to course_link.
    sql = _insights_sql("upgrade", "0005_assistant_usage:0006_skill_insights")
    history = sql.split("CREATE TABLE course_link_event", 1)[1].split(");", 1)[0]

    assert "REFERENCES" not in history.upper()
    assert "CHECK (action IN ('created', 'updated', 'removed'))" in " ".join(history.split())


def test_skill_insights_downgrade_drops_everything_and_rebuilds_the_task_kind() -> None:
    statements = _statements(_insights_sql("downgrade", "0006_skill_insights:0005_assistant_usage"))
    joined = " ; ".join(statements)

    for table in INSIGHTS_TABLES:
        assert f"DROP TABLE {table}" in joined
    for index in INSIGHTS_INDEXES:
        assert f"DROP INDEX {index}" in joined
    create = next(s for s in statements if s.startswith("CREATE TYPE match_task_kind "))
    values = {v.strip(" '") for v in create.split("(", 1)[1].rstrip(")").split(",")}
    assert values == KINDS_BEFORE_INSIGHTS
    # The refresh tasks go before the column changes type, or the cast would fail.
    order = [
        "DELETE FROM match_task WHERE kind = 'insights_refresh'",
        "ALTER TYPE match_task_kind RENAME TO match_task_kind_old",
        "CREATE TYPE match_task_kind AS ENUM",
        "ALTER TABLE match_task ALTER COLUMN kind TYPE match_task_kind",
        "DROP TYPE match_task_kind_old",
    ]
    positions = [joined.index(step) for step in order]
    assert positions == sorted(positions)


async def _scalar(sql: str, **params: object) -> object:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.begin() as connection:
            return await connection.scalar(text(sql), params)
    finally:
        await engine.dispose()


async def _execute(sql: str, **params: object) -> None:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.begin() as connection:
            await connection.execute(text(sql), params)
    finally:
        await engine.dispose()


async def _task_kinds() -> set[str]:
    rows = await _scalar(
        "SELECT array_agg(enumlabel::text) FROM pg_enum "
        "JOIN pg_type ON pg_type.oid = pg_enum.enumtypid WHERE typname = 'match_task_kind'"
    )
    assert isinstance(rows, list)
    return set(rows)


async def _insights_tables() -> set[str]:
    rows = await _scalar(
        "SELECT coalesce(array_agg(table_name::text), '{}') FROM information_schema.tables "
        "WHERE table_name = ANY(:names)",
        names=list(INSIGHTS_TABLES),
    )
    assert isinstance(rows, list)
    return set(rows)


@pytest.mark.integration
@requires_db
async def test_skill_insights_revision_downgrades_and_upgrades_on_a_database() -> None:
    marker = f"rev-{uuid.uuid4().hex[:12]}"
    result = _alembic("upgrade", "head")
    assert result.returncode == 0, result.stderr
    try:
        assert await _insights_tables() == set(INSIGHTS_TABLES)
        assert await _task_kinds() == KINDS_BEFORE_INSIGHTS | {"insights_refresh"}
        for kind in ("insights_refresh", "reconcile"):
            await _execute(
                "INSERT INTO match_task (id, kind, record_id, status) "
                "VALUES (gen_random_uuid(), CAST(:kind AS match_task_kind), :marker, 'queued')",
                kind=kind,
                marker=marker,
            )

        result = _alembic("downgrade", "0005_assistant_usage")
        assert result.returncode == 0, result.stderr

        assert await _insights_tables() == set()
        assert await _task_kinds() == KINDS_BEFORE_INSIGHTS
        remaining = await _scalar(
            "SELECT array_agg(kind::text) FROM match_task WHERE record_id = :marker",
            marker=marker,
        )
        # The refresh task is removed; every other task survives the type rebuild.
        assert remaining == ["reconcile"]
    finally:
        result = _alembic("upgrade", "head")
        await _execute("DELETE FROM match_task WHERE record_id = :marker", marker=marker)
    assert result.returncode == 0, result.stderr
    assert await _insights_tables() == set(INSIGHTS_TABLES)
    assert await _task_kinds() == KINDS_BEFORE_INSIGHTS | {"insights_refresh"}


# --- job-alerts: 0007_job_alerts (task 2.2) --------------------------------------

JOB_ALERT_TABLES = ("job_alert_setting", "job_alert_item", "job_alert", "job_alert_run")
JOB_ALERT_INDEXES = ("ix_job_alert_setting_record_id", "ix_job_alert_item_state_account")


def test_job_alerts_revision_matches_the_models_exactly() -> None:
    model_tables, model_indexes, _ = _matching_ddl(_model_ddl(JOB_ALERT_TABLES), JOB_ALERT_TABLES)
    migration_tables, migration_indexes, _ = _matching_ddl(
        _statements(_insights_sql("upgrade", "0006_skill_insights:0007_job_alerts")),
        JOB_ALERT_TABLES,
    )

    assert set(model_tables) == set(JOB_ALERT_TABLES)
    for name in JOB_ALERT_TABLES:
        assert migration_tables[name] == model_tables[name], name
    assert migration_indexes == model_indexes
    assert {index.split()[2] for index in migration_indexes} == set(JOB_ALERT_INDEXES)


def test_job_alerts_revision_creates_its_four_tables_and_nothing_else() -> None:
    statements = _statements(_insights_sql("upgrade", "0006_skill_insights:0007_job_alerts"))
    # Offline SQL wraps the revision in BEGIN / COMMIT and stamps alembic_version.
    bookkeeping = ("BEGIN", "COMMIT", "UPDATE alembic_version", "INSERT INTO alembic_version")
    changes = [s for s in statements if not s.startswith(bookkeeping)]
    created = sorted(s.split()[2] for s in changes if s.startswith("CREATE TABLE"))

    assert created == sorted(JOB_ALERT_TABLES)
    assert all(s.startswith(("CREATE TABLE", "CREATE INDEX")) for s in changes), changes
    joined = " ".join(statements)
    assert "UNIQUE (account_identifier, business_date)" in joined
    assert "REFERENCES job_alert (id) ON DELETE SET NULL" in joined


def test_job_alerts_downgrade_drops_everything_items_before_alerts() -> None:
    statements = _statements(_insights_sql("downgrade", "0007_job_alerts:0006_skill_insights"))
    joined = " ; ".join(statements)

    for table in JOB_ALERT_TABLES:
        assert f"DROP TABLE {table}" in joined
    for index in JOB_ALERT_INDEXES:
        assert f"DROP INDEX {index}" in joined
    # job_alert_item references job_alert, so it goes first.
    assert joined.index("DROP TABLE job_alert_item") < joined.index("DROP TABLE job_alert ")


async def _job_alert_tables() -> set[str]:
    rows = await _scalar(
        "SELECT coalesce(array_agg(table_name::text), '{}') FROM information_schema.tables "
        "WHERE table_name = ANY(:names)",
        names=list(JOB_ALERT_TABLES),
    )
    assert isinstance(rows, list)
    return set(rows)


@pytest.mark.integration
@requires_db
async def test_job_alerts_revision_downgrades_and_upgrades_on_a_database() -> None:
    result = _alembic("upgrade", "head")
    assert result.returncode == 0, result.stderr
    try:
        assert await _job_alert_tables() == set(JOB_ALERT_TABLES)
        result = _alembic("downgrade", "0006_skill_insights")
        assert result.returncode == 0, result.stderr
        assert await _job_alert_tables() == set()
        # The skill-insights tables below it are untouched.
        assert await _insights_tables() == set(INSIGHTS_TABLES)
    finally:
        result = _alembic("upgrade", "head")
    assert result.returncode == 0, result.stderr
    assert await _job_alert_tables() == set(JOB_ALERT_TABLES)


# --- job-alerts: 0008_job_alert_email_delivery (task 3.3) ---------------------------


def test_email_delivery_revision_matches_the_model() -> None:
    names = ("email_delivery",)
    model_tables, model_indexes, _ = _matching_ddl(_model_ddl(names), names)
    statements = _statements(
        _insights_sql("upgrade", "0007_job_alerts:0008_job_alert_email_delivery")
    )
    migration_tables, migration_indexes, _ = _matching_ddl(statements, names)

    assert migration_tables == model_tables
    assert migration_indexes == model_indexes
    # The status type is created with the table, and no address column exists.
    created = " ".join(statements)
    assert "CREATE TYPE email_delivery_status AS ENUM" in created
    assert "email" not in " ".join(model_tables["email_delivery"]).replace("email_delivery", "")


def test_email_delivery_downgrade_drops_the_table_and_its_type() -> None:
    joined = " ; ".join(
        _statements(_insights_sql("downgrade", "0008_job_alert_email_delivery:0007_job_alerts"))
    )
    order = [
        "DROP INDEX ix_email_delivery_idempotency_key",
        "DROP TABLE email_delivery",
        "DROP TYPE IF EXISTS email_delivery_status",
    ]
    positions = [joined.index(step) for step in order]
    assert positions == sorted(positions)


@pytest.mark.integration
@requires_db
async def test_email_delivery_revision_downgrades_and_upgrades_again() -> None:
    result = _alembic("upgrade", "head")
    assert result.returncode == 0, result.stderr
    try:
        result = _alembic("downgrade", "0007_job_alerts")
        assert result.returncode == 0, result.stderr
        assert await _scalar("SELECT to_regtype('email_delivery_status')::text") is None
        assert await _scalar("SELECT to_regclass('email_delivery')::text") is None
    finally:
        result = _alembic("upgrade", "head")
    assert result.returncode == 0, result.stderr
    assert await _scalar("SELECT to_regclass('email_delivery')::text") == "email_delivery"
