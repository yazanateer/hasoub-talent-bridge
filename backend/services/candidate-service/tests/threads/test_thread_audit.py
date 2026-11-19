"""File_View_Audit_Log entries for HL reads of thread Messages (threads 5.3 to 5.6, 5.8)."""

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import ViewType
from app.models.file_view_audit import FileViewAuditEntry
from app.services.errors import AuditUnavailable, NotFound
from app.services.file_audit import FileViewAuditService
from app.services.thread_hooks import CandidateThreadHooks
from app.services.threads import ThreadService
from tests.conftest import requires_db
from tests.factories import ADMIN, NOW, candidate, make_record, settings
from tests.fakes.recording import FixedClock

pytestmark = [pytest.mark.integration, requires_db]


async def audit_rows(db: AsyncSession, record_id: uuid.UUID) -> list[FileViewAuditEntry]:
    rows = await db.scalars(
        select(FileViewAuditEntry).where(FileViewAuditEntry.record_id == record_id)
    )
    return list(rows.all())


async def test_one_entry_per_admin_read_that_returns_messages(db_session: AsyncSession) -> None:
    svc = ThreadService(db_session, FixedClock(NOW), hooks=CandidateThreadHooks(settings()))
    rid = (await make_record(db_session, account="cand-1")).id
    started = await svc.start(
        session=ADMIN, record_id=rid, payload={"subject": "s", "body": "b", "post_key": "k"}
    )
    tid = started.thread.id
    assert await audit_rows(db_session, rid) == []  # posts are not audited

    page = await svc.read(session=ADMIN, record_id=rid, thread_id=tid)
    rows = await audit_rows(db_session, rid)
    assert len(rows) == 1
    entry = rows[0]
    assert (entry.view_type, entry.admin_identifier, entry.record_id) == (
        ViewType.THREADS,
        "admin-1",
        rid,
    )
    assert entry.cv_version_id is None  # no thread id, subject or body anywhere

    # An empty poll, a Candidate read, a list and a rejected read add nothing (5.3, 5.4).
    await svc.read(session=ADMIN, record_id=rid, thread_id=tid, cursor=page.cursor)
    await svc.read(session=candidate("cand-1"), record_id=None, thread_id=tid)
    await svc.list_threads(session=ADMIN, record_id=rid)
    with pytest.raises(NotFound):
        await svc.read(session=ADMIN, record_id=rid, thread_id=uuid.uuid4())
    assert len(await audit_rows(db_session, rid)) == 1


async def test_existing_view_types_are_kept() -> None:
    assert {v.value for v in ViewType} >= {"file", "timeline", "notes", "cv", "cv_original_file"}
    assert ViewType.THREADS.value == "threads"


class BrokenAudit(CandidateThreadHooks):
    async def on_read(self, db: AsyncSession, **kwargs: object) -> None:
        raise AuditUnavailable()


async def test_audit_failure_returns_no_messages(db_session: AsyncSession) -> None:
    rid = (await make_record(db_session, account="cand-1")).id
    ok = ThreadService(db_session, FixedClock(NOW), hooks=CandidateThreadHooks(settings()))
    tid = (
        await ok.start(
            session=ADMIN, record_id=rid, payload={"subject": "s", "body": "b", "post_key": "k"}
        )
    ).thread.id
    broken = ThreadService(db_session, FixedClock(NOW), hooks=BrokenAudit(settings()))
    with pytest.raises(AuditUnavailable):
        await broken.read(session=ADMIN, record_id=rid, thread_id=tid)


async def test_unwritable_entry_is_audit_unavailable(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    class FailingRecord(FileViewAuditService):
        async def record(self, **kwargs: object) -> None:
            raise AuditUnavailable()

    rid = (await make_record(db_session, account="cand-1")).id
    svc = ThreadService(db_session, FixedClock(NOW), hooks=CandidateThreadHooks(settings()))
    tid = (
        await svc.start(
            session=ADMIN, record_id=rid, payload={"subject": "s", "body": "b", "post_key": "k"}
        )
    ).thread.id
    monkeypatch.setattr("app.services.thread_hooks.FileViewAuditService", FailingRecord)
    with pytest.raises(AuditUnavailable):
        await svc.read(session=ADMIN, record_id=rid, thread_id=tid)
