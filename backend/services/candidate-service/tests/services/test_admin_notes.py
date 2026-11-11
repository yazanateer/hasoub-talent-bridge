"""AdminNoteService and AiNotesService against a real database (rolled back per test)."""

import uuid
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ai_usable_note import AiUsableNote
from app.models.candidate_timeline import CandidateTimelineEntry
from app.models.enums import NoteTier, TimelineEventType, ViewType
from app.models.file_view_audit import FileViewAuditEntry
from app.models.human_only_note import HumanOnlyNote
from app.services.admin_notes import AdminNoteService
from app.services.ai_notes import AiNotesService
from app.services.errors import Forbidden, NotFound, ValidationFailed
from app.services.file_audit import FileViewAuditService
from app.services.timeline import TimelineService
from tests.conftest import requires_db
from tests.factories import ADMIN, NOW, OTHER_ADMIN, REFERRER, candidate, make_record, settings
from tests.fakes.recording import FixedClock

pytestmark = [pytest.mark.integration, requires_db]

ARABIC_HEBREW = "  ملاحظة מועמד/ת strong in Python  "


def _notes(db: AsyncSession, clock: FixedClock | None = None) -> AdminNoteService:
    clock = clock or FixedClock(NOW)
    return AdminNoteService(db, FileViewAuditService(db, settings(), clock), clock)


async def _timeline(db: AsyncSession, record_id: uuid.UUID) -> list[CandidateTimelineEntry]:
    # Re-read: a refused action rolls back, which expires every loaded instance.
    rows = await db.scalars(
        select(CandidateTimelineEntry)
        .where(CandidateTimelineEntry.record_id == record_id)
        .order_by(CandidateTimelineEntry.created_at, CandidateTimelineEntry.seq)
        .execution_options(populate_existing=True)
    )
    return list(rows)


async def test_create_persists_trimmed_body_in_the_table_for_its_tier(
    db_session: AsyncSession,
) -> None:
    rid = (await make_record(db_session)).id
    notes = _notes(db_session)
    ai = await notes.create(session=ADMIN, record_id=rid, tier="AI_Usable", body=" ok ")
    human = await notes.create(
        session=ADMIN, record_id=rid, tier=NoteTier.HUMAN_ONLY, body=ARABIC_HEBREW
    )
    assert ai.body == "ok" and ai.tier is NoteTier.AI_USABLE and ai.author_identifier == "admin-1"
    assert human.body == ARABIC_HEBREW.strip()
    assert await db_session.get(AiUsableNote, ai.id) is not None
    assert await db_session.get(HumanOnlyNote, human.id) is not None
    assert await db_session.get(AiUsableNote, human.id) is None

    entries = [e for e in await _timeline(db_session, rid)]
    assert [e.event_type for e in entries] == [TimelineEventType.NOTE_CREATED] * 2
    assert entries[1].detail == {"note_id": str(human.id), "note_tier": "Human_Only"}
    assert entries[1].actor_id == "admin-1"
    assert all(ARABIC_HEBREW.strip() not in str(e.detail) for e in entries)


@pytest.mark.parametrize(
    ("tier", "body", "field"),
    [
        (None, "fine", "tier"),
        ("Everyone", "fine", "tier"),
        ("AI_Usable", "   ", "body"),
        ("Human_Only", "x" * 5001, "body"),
    ],
)
async def test_invalid_submissions_persist_nothing(
    db_session: AsyncSession, tier: Any, body: str, field: str
) -> None:
    rid = (await make_record(db_session)).id
    with pytest.raises(ValidationFailed) as exc:
        await _notes(db_session).create(session=ADMIN, record_id=rid, tier=tier, body=body)
    assert exc.value.field == field
    assert (
        await AdminNoteService(
            db_session, FileViewAuditService(db_session, settings())
        ).list_unaudited(record_id=rid)
        == []
    )


async def test_body_of_exactly_5000_after_trim_is_accepted(db_session: AsyncSession) -> None:
    rid = (await make_record(db_session)).id
    note = await _notes(db_session).create(
        session=ADMIN, record_id=rid, tier="AI_Usable", body=" " + "x" * 5000 + " "
    )
    assert len(note.body) == 5000


async def test_unknown_or_erased_record_is_not_found(db_session: AsyncSession) -> None:
    notes = _notes(db_session)
    with pytest.raises(NotFound):
        await notes.create(session=ADMIN, record_id=uuid.uuid4(), tier="AI_Usable", body="x")
    erased = (await make_record(db_session, erased_at=NOW)).id
    with pytest.raises(NotFound):
        await notes.create(session=ADMIN, record_id=erased, tier="AI_Usable", body="x")


@pytest.mark.parametrize("session", [candidate(), REFERRER])
async def test_non_admins_are_refused_by_the_service(
    db_session: AsyncSession, session: Any
) -> None:
    rid = (await make_record(db_session)).id
    notes = _notes(db_session)
    with pytest.raises(Forbidden):
        await notes.create(session=session, record_id=rid, tier="AI_Usable", body="x")
    with pytest.raises(Forbidden):
        await notes.list_for_record(session=session, record_id=rid)


async def test_listing_merges_tiers_in_creation_order_and_is_audited(
    db_session: AsyncSession,
) -> None:
    rid = (await make_record(db_session)).id
    clock = FixedClock(NOW)
    notes = _notes(db_session, clock)
    a = await notes.create(session=ADMIN, record_id=rid, tier="Human_Only", body="a")
    b = await notes.create(session=ADMIN, record_id=rid, tier="AI_Usable", body="b")
    clock.advance(timedelta(seconds=-5))
    c = await notes.create(session=ADMIN, record_id=rid, tier="Human_Only", body="c")
    listed = await notes.list_for_record(session=ADMIN, record_id=rid)
    # Equal timestamps keep creation order across the two tables; earlier times first.
    assert [n.id for n in listed] == [c.id, a.id, b.id]
    audit = (await db_session.scalars(select(FileViewAuditEntry))).all()
    assert [(e.view_type, e.admin_identifier) for e in audit] == [(ViewType.NOTES, "admin-1")]


async def test_only_the_author_edits_and_the_tier_never_changes(db_session: AsyncSession) -> None:
    rid = (await make_record(db_session)).id
    clock = FixedClock(NOW)
    notes = _notes(db_session, clock)
    note = await notes.create(session=ADMIN, record_id=rid, tier="Human_Only", body="old")

    with pytest.raises(Forbidden):
        await notes.edit(session=OTHER_ADMIN, record_id=rid, note_id=note.id, body="new")
    with pytest.raises(ValidationFailed) as exc:
        await notes.edit(
            session=ADMIN, record_id=rid, note_id=note.id, body="new", tier="AI_Usable"
        )
    assert exc.value.field == "tier"
    with pytest.raises(NotFound):
        await notes.edit(session=ADMIN, record_id=uuid.uuid4(), note_id=note.id, body="new")
    stored = await db_session.get(HumanOnlyNote, note.id, populate_existing=True)
    assert stored is not None and stored.body == "old"

    clock.advance(timedelta(minutes=1))
    edited = await notes.edit(
        session=ADMIN, record_id=rid, note_id=note.id, body=" new ", tier="Human_Only"
    )
    assert edited.body == "new" and edited.tier is NoteTier.HUMAN_ONLY
    assert edited.updated_at > edited.created_at
    events = [e.event_type for e in await _timeline(db_session, rid)]
    assert events == [TimelineEventType.NOTE_CREATED, TimelineEventType.NOTE_EDITED]


async def test_delete_removes_the_body_everywhere(db_session: AsyncSession) -> None:
    rid = (await make_record(db_session)).id
    notes = _notes(db_session)
    note = await notes.create(session=ADMIN, record_id=rid, tier="AI_Usable", body="gone")
    with pytest.raises(Forbidden):
        await notes.delete(session=OTHER_ADMIN, record_id=rid, note_id=note.id)
    await notes.delete(session=ADMIN, record_id=rid, note_id=note.id)
    assert await db_session.get(AiUsableNote, note.id) is None
    assert await AiNotesService(db_session).list_for_record(record_id=rid) == []
    with pytest.raises(NotFound):
        await AiNotesService(db_session).get(note_id=note.id)
    last = (await _timeline(db_session, rid))[-1]
    assert last.event_type is TimelineEventType.NOTE_DELETED


async def test_failed_timeline_append_persists_nothing(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    rid = (await make_record(db_session)).id

    async def broken(*_: object, **__: object) -> None:
        raise RuntimeError("timeline down")

    monkeypatch.setattr(TimelineService, "append", broken)
    with pytest.raises(RuntimeError):
        await _notes(db_session).create(session=ADMIN, record_id=rid, tier="AI_Usable", body="x")
    count = select(func.count()).where(AiUsableNote.record_id == rid)
    assert await db_session.scalar(count) == 0


async def test_ai_contract_returns_only_ai_usable_notes(db_session: AsyncSession) -> None:
    rid = (await make_record(db_session)).id
    notes = _notes(db_session)
    ai = await notes.create(session=ADMIN, record_id=rid, tier="AI_Usable", body="share")
    human = await notes.create(session=ADMIN, record_id=rid, tier="Human_Only", body="keep")
    contract = AiNotesService(db_session)
    listed = await contract.list_for_record(record_id=rid)
    assert [(n.note_id, n.body) for n in listed] == [(ai.id, "share")]
    assert (await contract.get(note_id=ai.id)).body == "share"
    with pytest.raises(NotFound):
        await contract.get(note_id=human.id)
    with pytest.raises(NotFound):
        await contract.get(note_id=uuid.uuid4())
    assert await contract.list_for_record(record_id=uuid.uuid4()) == []
