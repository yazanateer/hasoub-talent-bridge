"""Existing spec 2 and spec 4 reads, extended by candidate-file-and-admin-notes 6.1."""

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.candidate_timeline import CandidateTimelineEntry
from app.models.cv_document import CvDocument
from app.models.cv_version import CvVersion
from app.models.declined_retention import DeclinedErasureRetention
from app.models.enums import LifecycleState, ParseStatus, TimelineEventType, ViewType
from app.models.file_view_audit import FileViewAuditEntry
from app.schemas.candidate import CandidateProfileIn
from app.services.candidates import CandidateService
from app.services.cv import CvService
from app.services.errors import CoolingPeriodActive, NotFound
from app.services.timeline import ERASED_ACTOR, TimelineService
from tests.conftest import requires_db
from tests.factories import ADMIN, NOW, candidate, make_record, settings
from tests.fakes.recording import (
    FixedClock,
    RecordingAiMatching,
    RecordingNotifier,
    RecordingObjectStore,
)

pytestmark = [pytest.mark.integration, requires_db]

PROFILE = CandidateProfileIn(
    full_name="Dana",
    contact_email="dana@example.com",
    phone_number="+972500000000",
    location="Haifa",
    years_experience=3,
)


def _candidates(db: AsyncSession, clock: FixedClock | None = None) -> CandidateService:
    return CandidateService(db, RecordingNotifier(), settings(), clock or FixedClock(NOW))


def _cv(db: AsyncSession) -> CvService:
    return CvService(db, settings(), RecordingObjectStore(), RecordingAiMatching(), FixedClock(NOW))


async def _audit(
    db: AsyncSession, rid: uuid.UUID
) -> list[tuple[ViewType, uuid.UUID, uuid.UUID | None]]:
    rows = await db.scalars(
        select(FileViewAuditEntry)
        .where(FileViewAuditEntry.record_id == rid)
        .order_by(FileViewAuditEntry.seq)
    )
    return [(r.view_type, r.record_id, r.cv_version_id) for r in rows]


async def _with_cv(db: AsyncSession) -> tuple[uuid.UUID, uuid.UUID]:
    rid = (await make_record(db)).id
    document = CvDocument(id=uuid.uuid4(), record_id=rid)
    db.add(document)
    await db.flush()
    version = CvVersion(
        id=uuid.uuid4(),
        document_id=document.id,
        storage_ref=f"cv/{rid}/v/original",
        original_file_name="cv.pdf",
        detected_file_type="application/pdf",
        file_size_bytes=10,
        uploaded_at=NOW,
        parse_status=ParseStatus.PARSED,
        attempt=1,
    )
    db.add(version)
    await db.flush()
    document.current_version_id = version.id
    await db.commit()
    return rid, version.id


async def test_existing_admin_reads_are_audited(db_session: AsyncSession) -> None:
    rid, vid = await _with_cv(db_session)
    candidates = _candidates(db_session)
    cv = _cv(db_session)
    await candidates.get_record_admin(session=ADMIN, record_id=rid)
    await candidates.get_timeline(session=ADMIN, record_id=rid)
    await cv.read_document_admin(session=ADMIN, record_id=rid)
    await cv.file_access(session=ADMIN, record_id=rid, version_id=vid)
    await candidates.get_record_admin(session=ADMIN, record_id=rid)
    assert await _audit(db_session, rid) == [
        (ViewType.FILE, rid, None),
        (ViewType.TIMELINE, rid, None),
        (ViewType.CV, rid, None),
        (ViewType.CV_ORIGINAL_FILE, rid, vid),
        (ViewType.FILE, rid, None),
    ]
    # Viewing never appends a timeline entry (8.6).
    assert (
        await db_session.scalars(
            select(CandidateTimelineEntry).where(CandidateTimelineEntry.record_id == rid)
        )
    ).all() == []


async def test_rejected_and_candidate_reads_are_not_audited(db_session: AsyncSession) -> None:
    rid, vid = await _with_cv(db_session)
    candidates = _candidates(db_session)
    with pytest.raises(NotFound):
        await candidates.get_record_admin(session=ADMIN, record_id=uuid.uuid4())
    await _cv(db_session).file_access(session=candidate(), record_id=None, version_id=vid)
    await candidates.get_timeline(session=candidate(), record_id=rid)
    assert await _audit(db_session, rid) == []


async def test_review_queue_records_one_file_view_per_listed_record(
    db_session: AsyncSession,
) -> None:
    candidates = _candidates(db_session)
    rid = (await make_record(db_session)).id
    await candidates.move_to_review(session=ADMIN, record_id=rid)
    listed = await candidates.list_review_queue(session=ADMIN)
    assert rid in [r.id for r in listed]
    assert await _audit(db_session, rid) == [(ViewType.FILE, rid, None)]


async def test_candidate_timeline_is_allow_listed(db_session: AsyncSession) -> None:
    rid = (await make_record(db_session)).id
    timeline = TimelineService(db_session)
    for event in (TimelineEventType.REGISTERED, TimelineEventType.NOTE_CREATED):
        await timeline.append(
            record_id=rid,
            event_type=event,
            from_state=None,
            to_state=None,
            actor_id="x",
            at=NOW,
        )
    await db_session.commit()
    own = await _candidates(db_session).get_timeline(session=candidate(), record_id=rid)
    assert [e.event_type for e in own] == [TimelineEventType.REGISTERED]


async def test_erased_records_are_absent_everywhere(db_session: AsyncSession) -> None:
    rid = (await make_record(db_session, erased_at=NOW)).id
    candidates = _candidates(db_session)
    with pytest.raises(NotFound):
        await candidates.get_record_admin(session=ADMIN, record_id=rid)
    with pytest.raises(NotFound):
        await candidates.get_timeline(session=ADMIN, record_id=rid)
    with pytest.raises(NotFound):
        await _cv(db_session).read_document_admin(session=ADMIN, record_id=rid)
    with pytest.raises(NotFound):
        await candidates.read_own(session=candidate())


async def test_registration_honours_cooling_retention_of_an_erased_record(
    db_session: AsyncSession,
) -> None:
    db_session.add(
        DeclinedErasureRetention(
            record_id=uuid.uuid4(), account_identifier="cand-9", declined_at=NOW
        )
    )
    await db_session.commit()
    clock = FixedClock(NOW + timedelta(days=10))
    with pytest.raises(CoolingPeriodActive) as exc:
        await _candidates(db_session, clock).register(session=candidate("cand-9"), profile=PROFILE)
    assert exc.value.earliest == NOW + timedelta(days=180)

    clock.advance(timedelta(days=170))
    record = await _candidates(db_session, clock).register(
        session=candidate("cand-9"), profile=PROFILE
    )
    assert record.lifecycle_state is LifecycleState.REGISTERED
    # The elapsed retention row was purged lazily (design D5).
    retained = await db_session.scalars(
        select(DeclinedErasureRetention).where(
            DeclinedErasureRetention.account_identifier == "cand-9"
        )
    )
    assert retained.all() == []


async def test_scrub_for_erasure_removes_detail_and_candidate_actor(
    db_session: AsyncSession,
) -> None:
    rid = (await make_record(db_session)).id
    timeline = TimelineService(db_session)
    await timeline.append(
        record_id=rid,
        event_type=TimelineEventType.CV_UPLOADED,
        from_state=None,
        to_state=None,
        actor_id="cand-1",
        at=NOW,
        detail={"file": "x"},
    )
    await timeline.append(
        record_id=rid,
        event_type=TimelineEventType.DELETION_ERASING,
        from_state=None,
        to_state=None,
        actor_id="admin-1",
        at=NOW,
        detail={"deletion_status": "Erasing"},
    )
    await timeline.scrub_for_erasure(record_id=rid, candidate_actor_id="cand-1")
    await db_session.commit()
    rows = (
        await db_session.scalars(
            select(CandidateTimelineEntry)
            .where(CandidateTimelineEntry.record_id == rid)
            .order_by(CandidateTimelineEntry.seq)
            .execution_options(populate_existing=True)
        )
    ).all()
    assert [(r.actor_id, r.detail) for r in rows] == [
        (ERASED_ACTOR, None),
        ("admin-1", {"deletion_status": "Erasing"}),
    ]
