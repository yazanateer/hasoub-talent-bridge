"""CandidateFileService against a real database (rolled back per test) with faked peers."""

import os
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.models.confirmed_cv_facts import ConfirmedCvFacts
from app.models.cv_document import CvDocument
from app.models.cv_version import CvVersion
from app.models.deletion_request import DeletionRequest
from app.models.enums import (
    DeletionStatus,
    LifecycleState,
    NoteTier,
    ParseStatus,
    TimelineEventType,
    ViewType,
)
from app.models.file_view_audit import FileViewAuditEntry
from app.services.admin_notes import AdminNoteService
from app.services.candidate_file import CandidateFileService
from app.services.candidates import CandidateService
from app.services.cv import CvService
from app.services.errors import Forbidden, NotFound
from app.services.file_audit import FileViewAuditService
from app.services.timeline import TimelineService
from tests.conftest import requires_db
from tests.factories import ADMIN, NOW, candidate, make_record, settings
from tests.fakes.recording import (
    FixedClock,
    RecordingAiMatching,
    RecordingNotifier,
    RecordingObjectStore,
)

pytestmark = [pytest.mark.integration, requires_db]


class Env:
    def __init__(self, db: AsyncSession, *, isolation_level: str | None = None) -> None:
        self.db = db
        self.clock = FixedClock(NOW)
        self.store = RecordingObjectStore()
        self.ai = RecordingAiMatching()
        cfg = settings()
        self.audit = FileViewAuditService(db, cfg, self.clock)
        self.notes = AdminNoteService(db, self.audit, self.clock)
        self.service = CandidateFileService(
            db,
            candidates=CandidateService(db, RecordingNotifier(), cfg, self.clock, self.audit),
            cv=CvService(db, cfg, self.store, self.ai, self.clock, self.audit),
            notes=self.notes,
            audit=self.audit,
            store=self.store,
            isolation_level=isolation_level,
        )

    async def add_version(
        self, rid: uuid.UUID, status: ParseStatus, *, stored: bool = True, offset: int = 0
    ) -> CvVersion:
        document = await self.db.scalar(select(CvDocument).where(CvDocument.record_id == rid))
        if document is None:
            document = CvDocument(id=uuid.uuid4(), record_id=rid)
            self.db.add(document)
            await self.db.flush()
        vid = uuid.uuid4()
        ref = f"cv/{rid}/{vid}/original"
        version = CvVersion(
            id=vid,
            document_id=document.id,
            storage_ref=ref,
            original_file_name="cv.pdf",
            detected_file_type="application/pdf",
            file_size_bytes=3,
            uploaded_at=NOW + timedelta(minutes=offset),
            parse_status=status,
            attempt=1,
        )
        self.db.add(version)
        await self.db.flush()
        document.current_version_id = vid
        if status is ParseStatus.CONFIRMED:
            self.db.add(
                ConfirmedCvFacts(
                    id=uuid.uuid4(), version_id=vid, facts={"skills": "Python"}, confirmed_at=NOW
                )
            )
        if stored:
            await self.store.put(key=ref, data=b"pdf", content_type="application/pdf")
        await self.db.commit()
        return version

    async def audit_rows(self, rid: uuid.UUID) -> list[ViewType]:
        rows = await self.db.scalars(
            select(FileViewAuditEntry).where(FileViewAuditEntry.record_id == rid)
        )
        return [r.view_type for r in rows]


async def test_admin_file_is_complete_and_audited_once(db_session: AsyncSession) -> None:
    env = Env(db_session)
    rid = (await make_record(db_session, account="someone-else")).id
    confirmed = await env.add_version(rid, ParseStatus.CONFIRMED)
    parsed = await env.add_version(rid, ParseStatus.PARSED, stored=False, offset=1)
    ai = await env.notes.create(session=ADMIN, record_id=rid, tier="AI_Usable", body="ai note")
    human = await env.notes.create(session=ADMIN, record_id=rid, tier="Human_Only", body="secret")
    db_session.add(
        DeletionRequest(
            id=uuid.uuid4(),
            record_id=rid,
            status=DeletionStatus.REQUESTED,
            requested_at=NOW,
            updated_at=NOW,
        )
    )
    await db_session.commit()

    file = await env.service.get_admin_file(session=ADMIN, record_id=rid)

    assert file.record.id == rid and file.record.account_identifier == "someone-else"
    assert [n.id for n in file.notes] == [ai.id, human.id]
    assert {n.tier for n in file.notes} == {NoteTier.AI_USABLE, NoteTier.HUMAN_ONLY}
    assert [e.event_type for e in file.timeline] == [TimelineEventType.NOTE_CREATED] * 2
    versions = {v.id: v for v in file.cv.versions}
    assert versions[confirmed.id].confirmed_facts == {"skills": "Python"}
    assert versions[confirmed.id].file_available is True
    assert versions[parsed.id].confirmed_facts is None
    assert versions[parsed.id].file_available is False
    assert [v.is_current for v in file.cv.versions].count(True) == 1
    assert file.cv.current_facts == {"skills": "Python"}
    assert file.cv.current_facts_version_id == confirmed.id
    assert file.deletion_request is not None
    assert file.deletion_request.status is DeletionStatus.REQUESTED
    # No call to ai-matching-service and no storage reference in the response (2.5, 2.8).
    assert env.ai.call_count == 0
    serialized = file.model_dump_json()
    assert "cv/" not in serialized and "localhost:8005" not in serialized
    assert await env.audit_rows(rid) == [ViewType.FILE]


async def test_without_a_confirmed_version_the_facts_section_is_empty(
    db_session: AsyncSession,
) -> None:
    env = Env(db_session)
    rid = (await make_record(db_session)).id
    await env.add_version(rid, ParseStatus.PARSED)
    file = await env.service.get_admin_file(session=ADMIN, record_id=rid)
    assert file.cv.current_facts is None and file.cv.versions[0].confirmed_facts is None
    empty = await Env(db_session).service.get_admin_file(
        session=ADMIN, record_id=(await make_record(db_session, account="c2")).id
    )
    assert empty.cv.versions == [] and empty.cv.current_facts is None


async def test_storage_errors_mark_the_file_unavailable(db_session: AsyncSession) -> None:
    env = Env(db_session)
    rid = (await make_record(db_session)).id
    version = await env.add_version(rid, ParseStatus.UPLOADED)
    env.store.fail_exists.add(version.storage_ref)
    file = await env.service.get_admin_file(session=ADMIN, record_id=rid)
    assert file.cv.versions[0].file_available is False


async def test_missing_erased_or_forbidden_files_are_not_audited(db_session: AsyncSession) -> None:
    env = Env(db_session)
    with pytest.raises(NotFound):
        await env.service.get_admin_file(session=ADMIN, record_id=uuid.uuid4())
    erased = (await make_record(db_session, erased_at=NOW)).id
    with pytest.raises(NotFound):
        await env.service.get_admin_file(session=ADMIN, record_id=erased)
    live = (await make_record(db_session, account="c3")).id
    with pytest.raises(Forbidden):
        await env.service.get_admin_file(session=candidate("c3"), record_id=live)
    assert await env.audit_rows(erased) == [] and await env.audit_rows(live) == []


async def test_self_file_is_own_allow_listed_and_unaudited(db_session: AsyncSession) -> None:
    env = Env(db_session)
    mine = (
        await make_record(
            db_session,
            account="me",
            lifecycle_state=LifecycleState.DECLINED,
            decline_message="Not this time",
            declined_at=NOW,
        )
    ).id
    other = (await make_record(db_session, account="other", full_name="Someone Else")).id
    await env.add_version(mine, ParseStatus.CONFIRMED)
    await env.notes.create(session=ADMIN, record_id=mine, tier="Human_Only", body="secret")
    await TimelineService(db_session).append(
        record_id=mine,
        event_type=TimelineEventType.DELETION_REQUESTED,
        from_state=None,
        to_state=None,
        actor_id="me",
        at=NOW,
    )
    db_session.add(
        DeletionRequest(
            id=uuid.uuid4(),
            record_id=mine,
            status=DeletionStatus.ERASING,
            requested_at=NOW,
            updated_at=NOW,
        )
    )
    await db_session.commit()

    file = await env.service.get_self_file(session=candidate("me"))

    assert file.profile.id == mine and file.profile.decline_message == "Not this time"
    assert file.cv is not None and file.cv.current_facts == {"skills": "Python"}
    assert [e.event_type for e in file.timeline] == [TimelineEventType.DELETION_REQUESTED]
    assert file.deletion_request is not None
    assert file.deletion_request.status is DeletionStatus.ERASING
    assert "secret" not in file.model_dump_json() and str(other) not in file.model_dump_json()
    assert await env.audit_rows(mine) == []


async def test_self_file_hides_closed_requests_and_needs_a_record(db_session: AsyncSession) -> None:
    env = Env(db_session)
    rid = (await make_record(db_session, account="me")).id
    db_session.add(
        DeletionRequest(
            id=uuid.uuid4(),
            record_id=rid,
            status=DeletionStatus.CANCELLED,
            requested_at=NOW,
            updated_at=NOW,
        )
    )
    await db_session.commit()
    assert (await env.service.get_self_file(session=candidate("me"))).deletion_request is None
    with pytest.raises(NotFound):
        await env.service.get_self_file(session=candidate("nobody"))
    with pytest.raises(Forbidden):
        await env.service.get_self_file(session=ADMIN)


async def test_admin_file_reads_at_repeatable_read_in_a_fresh_session() -> None:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with async_sessionmaker(engine, expire_on_commit=False)() as db:
            env = Env(db, isolation_level="REPEATABLE READ")
            original = env.service._begin_snapshot

            async def spy() -> None:
                await original()
                level = await db.scalar(text("SHOW transaction_isolation"))
                assert level == "repeatable read"

            env.service._begin_snapshot = spy  # type: ignore[method-assign]
            with pytest.raises(NotFound):
                await env.service.get_admin_file(session=ADMIN, record_id=uuid.uuid4())
    finally:
        await engine.dispose()
