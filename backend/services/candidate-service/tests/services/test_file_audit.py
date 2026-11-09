"""FileViewAuditService against a real database (rolled back per test)."""

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import ViewType
from app.models.file_view_audit import AuditEntryImmutable, FileViewAuditEntry
from app.services.errors import AuditUnavailable, Forbidden, NotFound, ValidationFailed
from app.services.file_audit import FileViewAuditService, decode_cursor, encode_cursor
from tests.conftest import requires_db
from tests.factories import ADMIN, NOW, candidate, make_record, settings
from tests.fakes.recording import FixedClock

pytestmark = [pytest.mark.integration, requires_db]


def _service(db: AsyncSession, clock: FixedClock | None = None) -> FileViewAuditService:
    return FileViewAuditService(db, settings(), clock or FixedClock(NOW))


async def test_pages_are_newest_first_complete_and_bounded(db_session: AsyncSession) -> None:
    record = await make_record(db_session)
    clock = FixedClock(NOW)
    audit = _service(db_session, clock)
    for i in range(7):
        # Pairs of equal timestamps exercise the append-order tie-break.
        if i % 2 == 0:
            clock.advance(timedelta(seconds=1))
        await audit.record(admin_id=f"a{i}", record_id=record.id, view_type=ViewType.FILE)
    await audit.commit()

    seen: list[str] = []
    cursor: str | None = None
    while True:
        page = await audit.page(session=ADMIN, record_id=record.id, limit=3, cursor=cursor)
        assert len(page.entries) <= 3
        seen.extend(e.admin_identifier for e in page.entries)
        cursor = page.next_cursor
        if cursor is None:
            break
    assert seen == [f"a{i}" for i in reversed(range(7))]


async def test_empty_log_and_unknown_record(db_session: AsyncSession) -> None:
    record = await make_record(db_session)
    audit = _service(db_session)
    page = await audit.page(session=ADMIN, record_id=record.id, limit=None, cursor=None)
    assert page.entries == [] and page.next_cursor is None
    with pytest.raises(NotFound):
        await audit.page(session=ADMIN, record_id=uuid.uuid4(), limit=None, cursor=None)
    with pytest.raises(Forbidden):
        await audit.page(session=candidate(), record_id=record.id, limit=None, cursor=None)
    with pytest.raises(ValidationFailed):
        await audit.page(session=ADMIN, record_id=record.id, limit=None, cursor="%%%")


async def test_reading_the_log_writes_no_entry(db_session: AsyncSession) -> None:
    record = await make_record(db_session)
    audit = _service(db_session)
    await audit.page(session=ADMIN, record_id=record.id, limit=None, cursor=None)
    assert (await db_session.scalars(select(FileViewAuditEntry))).all() == []


async def test_entries_are_append_only(db_session: AsyncSession) -> None:
    record = await make_record(db_session)
    audit = _service(db_session)
    await audit.record(
        admin_id="a",
        record_id=record.id,
        view_type=ViewType.CV_ORIGINAL_FILE,
        cv_version_id=uuid.uuid4(),
    )
    await audit.commit()
    entry = await db_session.scalar(select(FileViewAuditEntry))
    assert entry is not None
    entry.admin_identifier = "changed"
    with pytest.raises(AuditEntryImmutable):
        await db_session.flush()
    await db_session.rollback()


async def test_scrub_nulls_cv_references_only(db_session: AsyncSession) -> None:
    record = await make_record(db_session)
    audit = _service(db_session)
    await audit.record(
        admin_id="a",
        record_id=record.id,
        view_type=ViewType.CV_ORIGINAL_FILE,
        cv_version_id=uuid.uuid4(),
    )
    await audit.scrub_cv_references(record_id=record.id)
    await audit.commit()
    entry = await db_session.scalar(
        select(FileViewAuditEntry).execution_options(populate_existing=True)
    )
    assert entry is not None and entry.cv_version_id is None
    assert entry.admin_identifier == "a" and entry.view_type is ViewType.CV_ORIGINAL_FILE


async def test_failed_append_raises_audit_unavailable(db_session: AsyncSession) -> None:
    audit = _service(db_session)
    # An over-long admin id violates the column, so the flush fails.
    with pytest.raises(AuditUnavailable):
        await audit.record(admin_id="x" * 200, record_id=uuid.uuid4(), view_type=ViewType.FILE)


def test_cursor_round_trip() -> None:
    assert decode_cursor(encode_cursor(NOW, 42)) == (NOW, 42)
