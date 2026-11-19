"""Candidate_Timeline entries for thread activity (threads 12.1 to 12.11)."""

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.candidate_thread import CandidateThreadMessage
from app.models.candidate_timeline import CandidateTimelineEntry
from app.models.enums import TimelineEventType
from app.schemas.timeline import TimelineEntryAdmin, TimelineEntrySelf
from app.services.errors import ThreadWriteFailed
from app.services.thread_hooks import CandidateThreadHooks
from app.services.threads import ThreadService
from app.services.timeline_visibility import candidate_visible
from tests.conftest import requires_db
from tests.factories import ADMIN, NOW, candidate, make_record, settings
from tests.fakes.recording import FixedClock

pytestmark = [pytest.mark.integration, requires_db]

MARKER = "TIMELINE-MARKER-55"
E = TimelineEventType


async def thread_entries(db: AsyncSession, record_id: object) -> list[CandidateTimelineEntry]:
    rows = await db.scalars(
        select(CandidateTimelineEntry)
        .where(
            CandidateTimelineEntry.record_id == record_id,
            CandidateTimelineEntry.event_type.in_([E.THREAD_STARTED, E.THREAD_MESSAGE_POSTED]),
        )
        .order_by(CandidateTimelineEntry.seq)
    )
    return list(rows.all())


async def test_one_entry_per_message_with_no_content(db_session: AsyncSession) -> None:
    svc = ThreadService(db_session, FixedClock(NOW), hooks=CandidateThreadHooks(settings()))
    rid = (await make_record(db_session, account="cand-1")).id
    started = await svc.start(
        session=ADMIN,
        record_id=rid,
        payload={"subject": f"S {MARKER}", "body": f"B {MARKER}", "post_key": "k"},
    )
    tid, first_at = started.thread.id, started.message.created_at
    await svc.post(
        session=candidate("cand-1"),
        record_id=None,
        thread_id=tid,
        payload={"body": f"R {MARKER}", "post_key": "r"},
    )
    await svc.post(
        session=ADMIN, record_id=rid, thread_id=tid, payload={"body": "x", "post_key": "a"}
    )
    # A resubmission and a read add nothing (12.9, 12.10).
    await svc.post(
        session=ADMIN, record_id=rid, thread_id=tid, payload={"body": "x", "post_key": "a"}
    )
    await svc.read(session=ADMIN, record_id=rid, thread_id=tid)

    entries = await thread_entries(db_session, rid)
    assert [e.event_type for e in entries] == [
        E.THREAD_STARTED,
        E.THREAD_MESSAGE_POSTED,
        E.THREAD_MESSAGE_POSTED,
    ]
    assert [e.actor_id for e in entries] == ["admin-1", "cand-1", "admin-1"]
    assert entries[0].created_at == first_at
    assert all(e.detail and e.detail["thread_id"] == str(tid) for e in entries)
    assert [e.detail and e.detail["author_label"] for e in entries] == [
        "HL",
        "Candidate",
        "HL",
    ]
    messages = await db_session.scalars(
        select(CandidateThreadMessage).where(CandidateThreadMessage.thread_id == tid)
    )
    assert len(entries) == len(messages.all())  # count property (12.11)
    for entry in entries:
        assert MARKER not in TimelineEntryAdmin.model_validate(entry).model_dump_json()

    # The Candidate sees type, thread id, label and time only (12.5, 12.7).
    visible = [TimelineEntrySelf.model_validate(e) for e in candidate_visible(entries)]
    assert len(visible) == 3
    dumped = [v.model_dump() for v in visible]
    assert dumped[2]["author_label"] == "HL" and dumped[2]["thread_id"] == tid
    for item in dumped:
        assert "actor_id" not in item and "detail" not in item
    assert "admin-1" not in str(dumped)


class FailingHooks(CandidateThreadHooks):
    async def on_posted(self, db: AsyncSession, **kwargs: object) -> None:
        raise ThreadWriteFailed()


async def test_timeline_failure_rolls_the_post_back(db_session: AsyncSession) -> None:
    rid = (await make_record(db_session, account="cand-1")).id
    ok = ThreadService(db_session, FixedClock(NOW), hooks=CandidateThreadHooks(settings()))
    tid = (
        await ok.start(
            session=ADMIN, record_id=rid, payload={"subject": "s", "body": "b", "post_key": "k"}
        )
    ).thread.id
    failing = ThreadService(db_session, FixedClock(NOW), hooks=FailingHooks(settings()))
    with pytest.raises(ThreadWriteFailed):
        await failing.post(
            session=ADMIN, record_id=rid, thread_id=tid, payload={"body": "x", "post_key": "p"}
        )
    page = await ok.read(session=ADMIN, record_id=rid, thread_id=tid)
    assert len(page.messages) == 1 and page.thread.message_count == 1
    assert len(await thread_entries(db_session, rid)) == 1
