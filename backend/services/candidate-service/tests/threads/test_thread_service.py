"""ThreadService against a rolled-back database (threads 1 to 4, 10, 11, 20.8, 20.12, 20.14).

The concurrency test commits through independent connections and cleans up after
itself; every other test runs in the rolled-back ``db_session``.
"""

import asyncio
import os
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.models.candidate_record import CandidateRecord
from app.models.candidate_thread import CandidateThread, CandidateThreadMessage
from app.models.candidate_timeline import CandidateTimelineEntry
from app.services.errors import Forbidden, NotFound, ValidationFailed
from app.services.session import Session
from app.services.thread_cursor import encode_cursor
from app.services.threads import MessageCommitted, ThreadService
from tests.conftest import requires_db
from tests.factories import ADMIN, NOW, REFERRER, candidate, make_record
from tests.fakes.recording import FixedClock

pytestmark = [pytest.mark.integration, requires_db]


def start_body(
    subject: str = "Interview prep", body: str = "Hello", key: str = "k1"
) -> dict[str, str]:
    return {"subject": subject, "body": body, "post_key": key}


def post_body(body: str, key: str) -> dict[str, str]:
    return {"body": body, "post_key": key}


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(NOW)


@pytest.fixture
def committed() -> list[MessageCommitted]:
    return []


@pytest.fixture
def svc(
    db_session: AsyncSession, clock: FixedClock, committed: list[MessageCommitted]
) -> ThreadService:
    async def record_commit(event: MessageCommitted) -> None:
        committed.append(event)

    return ThreadService(db_session, clock, after_commit=record_commit)


async def count(db: AsyncSession, model: Any, record_id: uuid.UUID) -> int:
    """Rows of ``model`` belonging to one record, so other data never matters."""
    threads = select(CandidateThread.id).where(CandidateThread.candidate_record_id == record_id)
    if model is CandidateThread:
        query = (
            select(func.count()).select_from(model).where(model.candidate_record_id == record_id)
        )
    elif model is CandidateThreadMessage:
        query = select(func.count()).select_from(model).where(model.thread_id.in_(threads))
    else:
        query = select(func.count()).select_from(model).where(model.record_id == record_id)
    return int(await db.scalar(query) or 0)


async def test_admin_and_candidate_start_threads_labelled_from_the_session(
    svc: ThreadService, db_session: AsyncSession, committed: list[MessageCommitted]
) -> None:
    record = await make_record(db_session, account="cand-1")
    by_admin = await svc.start(
        session=ADMIN,
        record_id=record.id,
        payload={**start_body(), "author_label": "Candidate", "author_account_id": "evil"},
    )
    assert by_admin.thread.candidate_record_id == record.id
    assert (by_admin.message.author_label, by_admin.message.author_account_id) == (
        "HL",
        "admin-1",
    )
    assert by_admin.message.position == 1 and by_admin.thread.message_count == 1
    by_candidate = await svc.start(
        session=candidate("cand-1"), record_id=None, payload=start_body(key="k2")
    )
    assert by_candidate.thread.candidate_record_id == record.id
    assert by_candidate.message.author_label == "Candidate"
    # Thread and first Message commit together, then dispatch is triggered.
    assert [c.message_id for c in committed] == [by_admin.message.id, by_candidate.message.id]


async def test_candidate_may_not_name_a_record(
    svc: ThreadService, db_session: AsyncSession
) -> None:
    record = await make_record(db_session, account="cand-1")
    record_id = record.id
    with pytest.raises(Forbidden):
        await svc.start(session=candidate("cand-1"), record_id=record_id, payload=start_body())
    with pytest.raises(Forbidden):
        await svc.start(
            session=candidate("cand-1"),
            record_id=None,
            payload={**start_body(), "candidate_record_id": str(record_id)},
        )
    assert await count(db_session, CandidateThread, record_id) == 0


async def test_referrer_is_forbidden_everywhere(
    svc: ThreadService, db_session: AsyncSession
) -> None:
    record = await make_record(db_session)
    for call in (
        svc.start(session=REFERRER, record_id=record.id, payload=start_body()),
        svc.list_threads(session=REFERRER, record_id=record.id),
    ):
        with pytest.raises(Forbidden):
            await call


async def test_missing_erased_or_unlinked_records_are_not_found_before_validation(
    svc: ThreadService, db_session: AsyncSession, clock: FixedClock
) -> None:
    with pytest.raises(NotFound):
        await svc.start(session=ADMIN, record_id=uuid.uuid4(), payload={"subject": ""})
    with pytest.raises(NotFound):
        await svc.start(session=candidate("nobody"), record_id=None, payload={})
    erased = await make_record(db_session, account="gone", erased_at=clock())
    with pytest.raises(NotFound):
        await svc.start(session=ADMIN, record_id=erased.id, payload=start_body())
    with pytest.raises(NotFound):
        await svc.list_threads(session=candidate("gone"), record_id=None)


async def test_every_lifecycle_state_allows_threads(
    svc: ThreadService, db_session: AsyncSession
) -> None:
    from app.models.enums import LifecycleState

    for i, state in enumerate(LifecycleState):
        record = await make_record(db_session, account=f"c{i}", lifecycle_state=state)
        await svc.start(session=ADMIN, record_id=record.id, payload=start_body(key=f"k{i}"))


async def test_invalid_input_creates_nothing(svc: ThreadService, db_session: AsyncSession) -> None:
    record_id = (await make_record(db_session)).id
    for payload in (
        start_body(subject=" "),
        start_body(subject="s" * 201),
        start_body(body=""),
        start_body(body="b" * 5001),
        start_body(body="a\x00"),
        start_body(key=""),
        "not an object",
    ):
        with pytest.raises(ValidationFailed):
            await svc.start(session=ADMIN, record_id=record_id, payload=payload)
    assert await count(db_session, CandidateThread, record_id) == 0
    assert await count(db_session, CandidateThreadMessage, record_id) == 0


async def test_posts_are_ordered_labelled_and_round_trip(
    svc: ThreadService, db_session: AsyncSession, clock: FixedClock
) -> None:
    record = await make_record(db_session, account="cand-1")
    thread = (await svc.start(session=ADMIN, record_id=record.id, payload=start_body())).thread
    bodies = ["  مرحبا\r\nשלום  ", "<b>bold</b> https://x.example", "‏RTL mark"]
    for i, body in enumerate(bodies):
        session: Session = candidate("cand-1") if i % 2 == 0 else ADMIN
        record_id = None if i % 2 == 0 else record.id
        clock.advance(timedelta(seconds=1))
        await svc.post(
            session=session,
            record_id=record_id,
            thread_id=thread.id,
            payload=post_body(body, f"p{i}"),
        )
    page = await svc.read(session=ADMIN, record_id=record.id, thread_id=thread.id)
    assert [m.position for m in page.messages] == [1, 2, 3, 4]
    assert [m.author_label for m in page.messages] == ["HL", "Candidate", "HL", "Candidate"]
    assert [m.body for m in page.messages[1:]] == ["مرحبا\r\nשלום", bodies[1], bodies[2]]
    stamps = [m.created_at for m in page.messages]
    assert stamps == sorted(stamps)
    assert page.next_cursor is None and page.cursor == encode_cursor(thread.id, 4)


async def test_timestamps_never_decrease_even_if_the_clock_goes_back(
    svc: ThreadService, db_session: AsyncSession, clock: FixedClock
) -> None:
    record = await make_record(db_session)
    thread = (await svc.start(session=ADMIN, record_id=record.id, payload=start_body())).thread
    clock.advance(timedelta(minutes=-5))
    message = await svc.post(
        session=ADMIN, record_id=record.id, thread_id=thread.id, payload=post_body("x", "p")
    )
    assert message.created_at >= thread.created_at


async def test_repeated_post_key_returns_the_original(
    svc: ThreadService, db_session: AsyncSession, committed: list[MessageCommitted]
) -> None:
    record = await make_record(db_session, account="cand-1")
    thread = (await svc.start(session=ADMIN, record_id=record.id, payload=start_body())).thread
    first = await svc.post(
        session=ADMIN, record_id=record.id, thread_id=thread.id, payload=post_body("one", "same")
    )
    again = await svc.post(
        session=ADMIN, record_id=record.id, thread_id=thread.id, payload=post_body("two", "same")
    )
    assert again.id == first.id and again.body == "one"
    # Another author may reuse the key: it is scoped to the author.
    other = await svc.post(
        session=candidate("cand-1"),
        record_id=None,
        thread_id=thread.id,
        payload=post_body("x", "same"),
    )
    assert other.id != first.id
    refreshed = await db_session.get(CandidateThread, thread.id)
    assert refreshed is not None and refreshed.message_count == 3
    assert len(committed) == 3  # the resubmission triggered nothing
    restarted = await svc.start(session=ADMIN, record_id=record.id, payload=start_body())
    assert restarted.thread.id == thread.id


async def test_isolation_between_candidates(svc: ThreadService, db_session: AsyncSession) -> None:
    mine = await make_record(db_session, account="cand-1")
    theirs = await make_record(db_session, account="cand-2")
    other_id = (await svc.start(session=ADMIN, record_id=theirs.id, payload=start_body())).thread.id
    del mine
    for call in (
        svc.read(session=candidate("cand-1"), record_id=None, thread_id=other_id),
        svc.read(session=candidate("cand-1"), record_id=None, thread_id=uuid.uuid4()),
        svc.post(
            session=candidate("cand-1"),
            record_id=None,
            thread_id=other_id,
            payload=post_body("x", "k"),
        ),
    ):
        with pytest.raises(NotFound) as caught:
            await call
        assert caught.value.message == "Not found."
    assert (await svc.list_threads(session=candidate("cand-1"), record_id=None)).threads == []
    # An admin route must address the thread's own record.
    with pytest.raises(NotFound):
        await svc.read(session=ADMIN, record_id=uuid.uuid4(), thread_id=other_id)


async def test_list_order_and_paging(
    svc: ThreadService, db_session: AsyncSession, clock: FixedClock
) -> None:
    record = await make_record(db_session)
    ids = []
    for i in range(5):
        clock.advance(timedelta(seconds=1))
        ids.append(
            (
                await svc.start(session=ADMIN, record_id=record.id, payload=start_body(key=f"k{i}"))
            ).thread.id
        )
    clock.advance(timedelta(seconds=1))
    await svc.post(
        session=ADMIN, record_id=record.id, thread_id=ids[0], payload=post_body("x", "p")
    )
    expected = [ids[0], ids[4], ids[3], ids[2], ids[1]]
    seen: list[uuid.UUID] = []
    token = None
    while True:
        page = await svc.list_threads(
            session=ADMIN, record_id=record.id, page_size=2, page_token=token
        )
        seen += [t.id for t in page.threads]
        token = page.next_page_token
        if token is None:
            break
    assert seen == expected
    with pytest.raises(ValidationFailed):
        await svc.list_threads(session=ADMIN, record_id=record.id, page_size=0)


async def test_message_cursor_paging_and_polling(
    svc: ThreadService, db_session: AsyncSession
) -> None:
    record = await make_record(db_session)
    thread = (await svc.start(session=ADMIN, record_id=record.id, payload=start_body())).thread
    for i in range(4):
        await svc.post(
            session=ADMIN,
            record_id=record.id,
            thread_id=thread.id,
            payload=post_body(str(i), f"p{i}"),
        )
    first = await svc.read(session=ADMIN, record_id=record.id, thread_id=thread.id, page_size=2)
    assert [m.position for m in first.messages] == [1, 2] and first.next_cursor
    second = await svc.read(
        session=ADMIN,
        record_id=record.id,
        thread_id=thread.id,
        cursor=first.next_cursor,
        page_size=2,
    )
    assert [m.position for m in second.messages] == [3, 4]
    last = await svc.read(
        session=ADMIN,
        record_id=record.id,
        thread_id=thread.id,
        cursor=second.next_cursor,
        page_size=2,
    )
    assert [m.position for m in last.messages] == [5] and last.next_cursor is None
    # Polling at the newest Message: empty, success, cursor unchanged (3.4, 20.8).
    newest = await svc.read(
        session=ADMIN, record_id=record.id, thread_id=thread.id, cursor=last.cursor
    )
    assert newest.messages == [] and newest.cursor == last.cursor
    other = (
        await svc.start(session=ADMIN, record_id=record.id, payload=start_body(key="o"))
    ).thread
    with pytest.raises(ValidationFailed) as caught:
        await svc.read(
            session=ADMIN, record_id=record.id, thread_id=other.id, cursor=first.next_cursor
        )
    assert caught.value.field == "cursor"


async def test_reads_write_nothing(svc: ThreadService, db_session: AsyncSession) -> None:
    record = await make_record(db_session, account="cand-1")
    thread = (await svc.start(session=ADMIN, record_id=record.id, payload=start_body())).thread
    before = await count(db_session, CandidateTimelineEntry, record.id)
    await svc.read(session=candidate("cand-1"), record_id=None, thread_id=thread.id)
    await svc.list_threads(session=candidate("cand-1"), record_id=None)
    assert not db_session.new and not db_session.dirty
    assert await count(db_session, CandidateTimelineEntry, record.id) == before


@pytest.fixture
async def committing() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


async def test_concurrent_posts_get_distinct_positions(
    committing: async_sessionmaker[AsyncSession],
) -> None:
    account = f"conc-{uuid.uuid4().hex[:8]}"
    async with committing() as db:
        record = await make_record(db, account=account)
        start = await ThreadService(db).start(
            session=ADMIN, record_id=record.id, payload=start_body()
        )
    try:

        async def one(i: int) -> None:
            async with committing() as db:
                session: Session = ADMIN if i % 2 else candidate(account)
                await ThreadService(db).post(
                    session=session,
                    record_id=record.id if i % 2 else None,
                    thread_id=start.thread.id,
                    payload=post_body(f"m{i}", f"concurrent-{i}"),
                )

        await asyncio.gather(*(one(i) for i in range(8)))
        async with committing() as db:
            positions = (
                await db.scalars(
                    select(CandidateThreadMessage.position)
                    .where(CandidateThreadMessage.thread_id == start.thread.id)
                    .order_by(CandidateThreadMessage.position)
                )
            ).all()
            thread = await db.get(CandidateThread, start.thread.id)
            assert list(positions) == list(range(1, 10))
            assert thread is not None and thread.message_count == 9
    finally:
        async with committing() as db:
            await db.execute(
                delete(CandidateThreadMessage).where(
                    CandidateThreadMessage.thread_id == start.thread.id
                )
            )
            await db.execute(
                delete(CandidateTimelineEntry).where(CandidateTimelineEntry.record_id == record.id)
            )
            await db.execute(delete(CandidateThread).where(CandidateThread.id == start.thread.id))
            await db.execute(delete(CandidateRecord).where(CandidateRecord.id == record.id))
            await db.commit()
