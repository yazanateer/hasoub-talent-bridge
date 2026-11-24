"""demo-purge (ui-integration-and-demo-readiness 12.2-12.6, 12.10, 12.13)."""

import os
import uuid
from collections.abc import AsyncIterator

import pytest
from sqlalchemy import (
    Column,
    ForeignKey,
    MetaData,
    String,
    Table,
    Uuid,
    func,
    insert,
    select,
    text,
)
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, create_async_engine

from app import cli
from app.services.demo_purge import (
    SPEC,
    DemoPurgeRefused,
    PurgeSpec,
    Root,
    check_environment,
    load_metadata,
    purge,
    reachable_tables,
)
from tests.conftest import requires_db


def test_every_table_is_purged_or_deliberately_ignored() -> None:
    metadata = load_metadata()
    tables = set(metadata.tables)
    reachable = reachable_tables(metadata, SPEC)
    missing = tables - reachable - set(SPEC.ignored)
    assert missing == set(), f"tables neither purged nor listed as ignored: {missing}"
    assert reachable & set(SPEC.ignored) == set()
    assert all(reason.strip() for reason in SPEC.ignored.values())
    for root in SPEC.roots:
        for column in root.columns:
            assert column in metadata.tables[root.table].c, (root.table, column)
        for column, _ in root.exports:
            assert column in metadata.tables[root.table].c, (root.table, column)


@pytest.mark.parametrize("app_env", ["prod", "staging", "test", "", "DEV"])
def test_refuses_any_environment_but_dev(app_env: str) -> None:
    with pytest.raises(DemoPurgeRefused, match="APP_ENV"):
        check_environment(app_env)
    check_environment("dev")


def test_command_refuses_outside_dev_without_touching_the_database(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    class _Settings:
        app_env = "prod"

    def _no_db() -> None:
        raise AssertionError("the database must not be opened")

    monkeypatch.setattr(cli, "get_settings", lambda: _Settings())
    monkeypatch.setattr(cli, "get_sessionmaker", _no_db)
    assert cli.main(["demo-purge", "--account-ids", "a"]) == 2
    assert "APP_ENV" in capsys.readouterr().err


# --- the engine against real Postgres, on synthetic tables, rolled back ---------

_meta = MetaData()
_accounts = Table(
    "zz_purge_account",
    _meta,
    Column("id", Uuid, primary_key=True),
    Column("email", String(100)),
)
_docs = Table(
    "zz_purge_doc",
    _meta,
    Column("id", Uuid, primary_key=True),
    Column("owner", String(64)),
    # Cycle with zz_purge_version, like cv_document.current_version_id.
    Column(
        "current_version_id",
        Uuid,
        ForeignKey("zz_purge_version.id", use_alter=True, name="zz_fk_current"),
        nullable=True,
    ),
)
_versions = Table(
    "zz_purge_version",
    _meta,
    Column("id", Uuid, primary_key=True),
    Column("doc_id", Uuid, ForeignKey("zz_purge_doc.id"), nullable=False),
)
_links = Table(
    "zz_purge_link",
    _meta,
    Column("version_id", Uuid, ForeignKey("zz_purge_version.id"), primary_key=True),
    Column("tag", String(10), primary_key=True),
)
_log = Table(
    "zz_purge_log",
    _meta,
    Column("id", Uuid, primary_key=True),
    Column("account_id", String(64)),
)
_guarded = Table(
    "zz_purge_guarded",
    _meta,
    Column("id", Uuid, primary_key=True),
    Column("account_id", String(64)),
)
_SPEC = PurgeSpec(
    roots=(
        Root("zz_purge_account", ("email",), "like:demo.%@example.org", (("id", "accounts"),)),
        Root("zz_purge_doc", ("owner",), "accounts"),
        Root("zz_purge_log", ("account_id",), "accounts"),
        Root("zz_purge_guarded", ("account_id",), "accounts"),
    ),
    suspended_triggers=("zz_purge_guarded",),
)


@pytest.fixture
async def connection() -> AsyncIterator[AsyncConnection]:
    url = os.getenv("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL not set; skipping integration test")
    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            outer = await conn.begin()
            try:
                await conn.run_sync(_meta.create_all)
                await conn.execute(
                    text(
                        "CREATE FUNCTION zz_purge_guard() RETURNS trigger LANGUAGE plpgsql AS "
                        "$$ BEGIN RAISE EXCEPTION 'append-only'; END; $$"
                    )
                )
                await conn.execute(
                    text(
                        "CREATE TRIGGER zz_purge_guard BEFORE UPDATE OR DELETE ON "
                        "zz_purge_guarded FOR EACH ROW EXECUTE FUNCTION zz_purge_guard()"
                    )
                )
                yield conn
            finally:
                await outer.rollback()
    finally:
        await engine.dispose()


async def _count(db: AsyncSession, table: Table) -> int:
    return int((await db.execute(select(func.count()).select_from(table))).scalar_one())


@pytest.mark.integration
@requires_db
async def test_purge_removes_demo_rows_and_their_children_only(
    connection: AsyncConnection,
) -> None:
    demo, other = uuid.uuid4(), uuid.uuid4()
    await connection.execute(
        insert(_accounts),
        [
            {"id": demo, "email": "demo.candidate.1@example.org"},
            {"id": other, "email": "real.person@example.com"},
        ],
    )
    docs = {}
    for owner in (demo, other):
        doc, version = uuid.uuid4(), uuid.uuid4()
        docs[owner] = doc
        await connection.execute(insert(_docs).values(id=doc, owner=str(owner)))
        await connection.execute(insert(_versions).values(id=version, doc_id=doc))
        await connection.execute(
            _docs.update().where(_docs.c.id == doc).values(current_version_id=version)
        )
        await connection.execute(
            insert(_links),
            [{"version_id": version, "tag": "a"}, {"version_id": version, "tag": "b"}],
        )
        await connection.execute(insert(_log).values(id=uuid.uuid4(), account_id=str(owner)))
        await connection.execute(insert(_guarded).values(id=uuid.uuid4(), account_id=str(owner)))

    db = AsyncSession(bind=connection, join_transaction_mode="create_savepoint")
    counts = await purge(db, _meta, _SPEC, {})
    assert counts == {
        "zz_purge_account": 1,
        "zz_purge_doc": 1,
        "zz_purge_version": 1,
        "zz_purge_link": 2,
        "zz_purge_log": 1,
        "zz_purge_guarded": 1,
    }
    for table in (_accounts, _docs, _versions, _log, _guarded):
        assert await _count(db, table) == 1
    assert await _count(db, _links) == 2
    remaining: uuid.UUID = (await db.execute(select(_docs.c.id))).scalar_one()
    assert remaining == docs[other]

    # The append-only guard is active again for everything else.
    with pytest.raises(DBAPIError, match="append-only"):
        async with db.begin_nested():
            await db.execute(_guarded.delete())

    # A second run finds nothing: the command is safe to repeat.
    assert await purge(db, _meta, _SPEC, {}) == {}
