"""demo-purge (ui-integration-and-demo-readiness 12.2-12.6, 12.10, 12.13)."""

import os
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime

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
from app.models import (
    CommunitySkillStat,
    CourseLink,
    CourseLinkEvent,
    InsightsRun,
    JobAlert,
    JobAlertItem,
    JobAlertRun,
    JobAlertSetting,
)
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


# --- skill-gap-insights 2.2: the real course link tables -------------------------


def _link(actor: str) -> CourseLink:
    now = datetime(2026, 11, 27, tzinfo=UTC)
    return CourseLink(
        id=uuid.uuid4(),
        skill="python",
        title="Python for beginners",
        url="https://hasoub.example.org/courses/python",
        created_at=now,
        updated_at=now,
        actor_account_identifier=actor,
    )


def _history(link: CourseLink, action: str, actor: str) -> CourseLinkEvent:
    return CourseLinkEvent(
        id=uuid.uuid4(),
        link_id=link.id,
        action=action,
        skill=link.skill,
        title=link.title,
        url=link.url,
        actor_account_identifier=actor,
        created_at=link.created_at,
    )


@pytest.mark.integration
@requires_db
async def test_purge_removes_course_links_and_history_of_demo_admins_only(
    db_session: AsyncSession,
) -> None:
    demo, real = f"acc-demo-{uuid.uuid4().hex[:8]}", f"acc-real-{uuid.uuid4().hex[:8]}"
    demo_link, real_link = _link(demo), _link(real)
    skill = f"zz-skill-{uuid.uuid4().hex[:8]}"
    run_id = uuid.uuid4()
    db_session.add_all(
        [
            demo_link,
            real_link,
            _history(demo_link, "created", demo),
            _history(demo_link, "updated", demo),
            _history(real_link, "created", real),
            CommunitySkillStat(
                skill=skill,
                jobs_required=1,
                jobs_nice_to_have=0,
                candidates_required_gap=1,
                candidates_any_gap=1,
                candidates_have=0,
            ),
            InsightsRun(
                id=run_id,
                computed_at=datetime(2026, 11, 27, tzinfo=UTC),
                open_jobs=1,
                eligible_candidates=1,
            ),
        ]
    )
    await db_session.flush()

    counts = await purge(db_session, load_metadata(), SPEC, {"accounts": {demo}})

    # The append-only history is removed through the purge, never through the ORM.
    assert counts == {"course_link": 1, "course_link_event": 2}
    links = (
        await db_session.scalars(
            select(CourseLink.actor_account_identifier).where(
                CourseLink.id.in_([demo_link.id, real_link.id])
            )
        )
    ).all()
    assert links == [real]
    actors = (
        await db_session.scalars(
            select(CourseLinkEvent.actor_account_identifier).where(
                CourseLinkEvent.actor_account_identifier.in_([demo, real])
            )
        )
    ).all()
    assert actors == [real]
    # Counts with no person or job id stay until the next refresh rebuilds them.
    assert await db_session.get(CommunitySkillStat, skill) is not None
    assert await db_session.get(InsightsRun, run_id) is not None
    assert await purge(db_session, load_metadata(), SPEC, {"accounts": {demo}}) == {}


@pytest.mark.integration
@requires_db
async def test_purge_removes_job_alert_rows_of_demo_candidates_and_jobs_only(
    db_session: AsyncSession,
) -> None:
    """job-alerts 2.2: settings, alerts and items of demo accounts and demo jobs go."""
    tag = uuid.uuid4().hex[:8]
    demo, real = f"acc-demo-{tag}", f"acc-real-{tag}"
    demo_job, real_job = f"job-demo-{tag}", f"job-real-{tag}"
    now = datetime(2026, 11, 28, 7, tzinfo=UTC)
    day = datetime(2026, 11, 28).date()
    demo_alert = JobAlert(
        id=uuid.uuid4(), account_identifier=demo, business_date=day, state="sent", created_at=now
    )
    real_alert = JobAlert(
        id=uuid.uuid4(), account_identifier=real, business_date=day, state="sent", created_at=now
    )

    def setting(account: str) -> JobAlertSetting:
        return JobAlertSetting(
            account_identifier=account,
            record_id=f"rec-{account}",
            enabled=True,
            changed_at=now,
            created_at=now,
        )

    def item(account: str, job: str, alert: JobAlert | None = None) -> JobAlertItem:
        return JobAlertItem(
            account_identifier=account,
            job_id=job,
            state="sent" if alert else "pending",
            discovered_at=now,
            job_alert_id=alert.id if alert else None,
        )

    db_session.add_all([demo_alert, real_alert, setting(demo), setting(real)])
    await db_session.flush()
    db_session.add_all(
        [
            item(demo, real_job, demo_alert),  # a demo Candidate's item on a real job
            item(demo, f"job-other-{tag}"),  # pending, pointing at no alert
            item(real, demo_job),  # a real Candidate's item on a demo job
            item(real, real_job, real_alert),  # stays
            JobAlertRun(business_date=day, started_at=now, sent=2),
        ]
    )
    await db_session.flush()

    counts = await purge(
        db_session, load_metadata(), SPEC, {"accounts": {demo}, "jobs": {demo_job}}
    )

    assert counts == {"job_alert_setting": 1, "job_alert": 1, "job_alert_item": 3}
    left = (
        await db_session.execute(
            select(JobAlertItem.account_identifier, JobAlertItem.job_id).where(
                JobAlertItem.account_identifier.in_([demo, real])
            )
        )
    ).all()
    assert left == [(real, real_job)]
    assert await db_session.get(JobAlertSetting, real) is not None
    assert await db_session.get(JobAlert, real_alert.id) is not None
    # Run dates and counts carry no person or job id and stay.
    assert await db_session.get(JobAlertRun, day) is not None
