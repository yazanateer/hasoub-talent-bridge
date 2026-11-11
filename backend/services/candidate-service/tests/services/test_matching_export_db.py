"""MatchingExportService against a real database (rolled back per test).

Exercises the C1 page and lookup, the current-facts selection per record and the
idempotent C6 override event (matching-and-scoring 1.3; 4.5, 5.9, NFR 1.3).
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.candidate_record import CandidateRecord
from app.models.candidate_timeline import CandidateTimelineEntry
from app.models.confirmed_cv_facts import ConfirmedCvFacts
from app.models.cv_document import CvDocument
from app.models.cv_version import CvVersion
from app.models.enums import LifecycleState, ParseStatus, TimelineEventType
from app.services.errors import NotFound
from app.services.matching_export import MatchingExportService, OverrideEvent
from tests.conftest import requires_db

pytestmark = [pytest.mark.integration, requires_db]

NOW = datetime(2026, 11, 9, 12, 0, tzinfo=UTC)


async def _record(
    db: AsyncSession,
    *,
    current: bool = True,
    state: LifecycleState = LifecycleState.APPROVED_ACTIVE,
) -> CandidateRecord:
    record = CandidateRecord(
        id=uuid.uuid4(),
        account_identifier=f"acc-{uuid.uuid4()}",
        is_current=current,
        full_name="Dana",
        contact_email="dana@example.com",
        phone_number="+972500000000",
        location="Haifa",
        years_experience=3,
        key_skills=["python"],
        lifecycle_state=state,
    )
    db.add(record)
    await db.commit()
    return record


async def _version(
    db: AsyncSession,
    record: CandidateRecord,
    *,
    status: ParseStatus,
    uploaded_at: datetime,
    facts: dict[str, str] | None = None,
    make_current: bool = True,
) -> CvVersion:
    document = await db.scalar(select(CvDocument).where(CvDocument.record_id == record.id))
    if document is None:
        document = CvDocument(id=uuid.uuid4(), record_id=record.id, created_at=uploaded_at)
        db.add(document)
        await db.flush()
    version = CvVersion(
        id=uuid.uuid4(),
        document_id=document.id,
        storage_ref=f"local://{uuid.uuid4()}",
        original_file_name="cv.pdf",
        detected_file_type="application/pdf",
        file_size_bytes=10,
        uploaded_at=uploaded_at,
        parse_status=status,
        attempt=1,
        created_at=uploaded_at,
    )
    db.add(version)
    await db.flush()
    if make_current:
        document.current_version_id = version.id
    if facts is not None:
        db.add(
            ConfirmedCvFacts(
                id=uuid.uuid4(),
                version_id=version.id,
                facts=facts,
                confirmed_at=uploaded_at + timedelta(minutes=1),
            )
        )
    await db.commit()
    return version


async def _entries(db: AsyncSession, record_id: uuid.UUID) -> list[CandidateTimelineEntry]:
    result = await db.scalars(
        select(CandidateTimelineEntry)
        .where(CandidateTimelineEntry.record_id == record_id)
        .order_by(CandidateTimelineEntry.seq)
    )
    return list(result.all())


# --- C1 -----------------------------------------------------------------------


async def test_get_eligible_exports_current_facts_without_contacts(
    db_session: AsyncSession,
) -> None:
    record = await _record(db_session)
    await _version(db_session, record, status=ParseStatus.PARSED, uploaded_at=NOW)
    service = MatchingExportService(db_session)

    unconfirmed = await service.get_eligible(record_id=record.id)
    assert unconfirmed is not None
    assert unconfirmed.facts_version_id is None and unconfirmed.facts is None

    confirmed = await _version(
        db_session,
        record,
        status=ParseStatus.CONFIRMED,
        uploaded_at=NOW + timedelta(hours=1),
        facts={"skill_1": "Kubernetes"},
    )
    profile = await service.get_eligible(record_id=record.id)
    assert profile is not None
    assert profile.facts_version_id == confirmed.id
    assert profile.facts == {"skill_1": "Kubernetes"}
    assert profile.profile.key_skills == ["python"]
    assert "dana@example.com" not in repr(profile)


async def test_get_eligible_ignores_non_current_and_unknown_records(
    db_session: AsyncSession,
) -> None:
    prior = await _record(db_session, current=False, state=LifecycleState.DECLINED)
    service = MatchingExportService(db_session)

    assert await service.get_eligible(record_id=prior.id) is None
    assert await service.get_eligible(record_id=uuid.uuid4()) is None


async def test_erased_record_is_absent_from_every_contract_path(db_session: AsyncSession) -> None:
    """candidate-file-and-admin-notes 13.16: an erased shell is treated as absent."""
    record = await _record(db_session)
    # Read the id now: a rollback inside the service expires the instance.
    record_id = record.id
    record.erased_at = NOW
    await db_session.commit()
    service = MatchingExportService(db_session)

    assert await service.get_eligible(record_id=record_id) is None
    page = await service.list_eligible(since=None, cursor=None, limit=200)
    assert record_id not in {item.record_id for item in page.items}
    with pytest.raises(NotFound):
        await service.append_override_event(event=_event(record_id))
    assert await _entries(db_session, record_id) == []


async def test_current_facts_prefer_the_current_confirmed_version(db_session: AsyncSession) -> None:
    record = await _record(db_session)
    older = await _version(
        db_session,
        record,
        status=ParseStatus.CONFIRMED,
        uploaded_at=NOW,
        facts={"v": "old"},
    )
    # A newer upload that is only Parsed: the older Confirmed facts stay current.
    await _version(db_session, record, status=ParseStatus.PARSED, uploaded_at=NOW + timedelta(1))
    service = MatchingExportService(db_session)

    profile = await service.get_eligible(record_id=record.id)

    assert profile is not None
    assert profile.facts_version_id == older.id and profile.facts == {"v": "old"}


async def test_list_eligible_pages_in_order_and_excludes_non_current(
    db_session: AsyncSession,
) -> None:
    records = [await _record(db_session) for _ in range(3)]
    await _record(db_session, current=False)
    service = MatchingExportService(db_session)
    mine = {r.id for r in records}

    seen: list[uuid.UUID] = []
    cursor: str | None = None
    pages = 0
    while True:
        page = await service.list_eligible(since=None, cursor=cursor, limit=2)
        pages += 1
        seen.extend(item.record_id for item in page.items)
        assert len(page.items) <= 2
        if page.next_cursor is None:
            break
        cursor = page.next_cursor
        assert pages < 1000

    assert mine <= set(seen)
    assert len(seen) == len(set(seen))  # no row twice across pages


async def test_list_eligible_since_sees_a_later_confirmation(db_session: AsyncSession) -> None:
    record = await _record(db_session)
    service = MatchingExportService(db_session)
    record_updated = (await service.get_eligible(record_id=record.id)).updated_at  # type: ignore[union-attr]
    after_profile = record_updated + timedelta(seconds=1)

    page = await service.list_eligible(since=after_profile, cursor=None, limit=200)
    assert record.id not in {item.record_id for item in page.items}

    await _version(
        db_session,
        record,
        status=ParseStatus.CONFIRMED,
        uploaded_at=after_profile + timedelta(minutes=5),
        facts={"skill_1": "Go"},
    )
    page = await service.list_eligible(since=after_profile, cursor=None, limit=200)
    [item] = [i for i in page.items if i.record_id == record.id]
    assert item.facts == {"skill_1": "Go"}
    assert item.updated_at >= after_profile


# --- C6 -----------------------------------------------------------------------


def _event(record_id: uuid.UUID, key: str = "override-1") -> OverrideEvent:
    return OverrideEvent(
        record_id=record_id,
        actor_id="acc-admin",
        idempotency_key=key,
        detail={
            "job_id": str(uuid.uuid4()),
            "job_title": "Backend",
            "score": 61,
            "band": "Possible_Fit",
        },
    )


async def test_override_event_is_appended_once_per_key(db_session: AsyncSession) -> None:
    record = await _record(db_session)
    # Read the id now: a rollback inside the service expires the instance.
    record_id = record.id
    service = MatchingExportService(db_session, clock=lambda: NOW)

    await service.append_override_event(event=_event(record_id))
    await service.append_override_event(event=_event(record_id))
    await service.append_override_event(event=_event(record_id, key="override-2"))

    entries = await _entries(db_session, record_id)
    assert [e.event_type for e in entries] == [TimelineEventType.MATCH_OVERRIDE_RECOMMENDED] * 2
    assert [e.detail["idempotency_key"] for e in entries if e.detail] == [
        "override-1",
        "override-2",
    ]
    first = entries[0]
    assert first.actor_id == "acc-admin" and first.created_at == NOW
    assert first.from_state is None and first.to_state is None
    assert first.detail is not None and first.detail["score"] == 61


async def test_override_event_for_unknown_record_changes_nothing(db_session: AsyncSession) -> None:
    before = int(
        await db_session.scalar(select(func.count()).select_from(CandidateTimelineEntry)) or 0
    )
    service = MatchingExportService(db_session)

    with pytest.raises(NotFound):
        await service.append_override_event(event=_event(uuid.uuid4()))

    after = int(
        await db_session.scalar(select(func.count()).select_from(CandidateTimelineEntry)) or 0
    )
    assert after == before
