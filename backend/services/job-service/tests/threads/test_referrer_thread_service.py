"""ReferrerThreadService against a rolled-back database (threads 6 to 9, 11, 13)."""

import asyncio
import os
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.models.enums import JobSource, JobStatus
from app.models.job import Job
from app.models.referrer_thread import (
    ReferrerThread,
    ReferrerThreadEvent,
    ReferrerThreadMessage,
)
from app.services.errors import (
    DependencyUnavailable,
    Forbidden,
    NotFound,
    ThreadReferrerNotApproved,
    ValidationFailed,
)
from app.services.referrer_threads import MessageCommitted, ReferrerThreadService
from app.services.session import ApprovalState
from tests.conftest import requires_db
from tests.factories import ADMIN, CANDIDATE, FakeIdentity, FixedClock, make_job, referrer

pytestmark = [pytest.mark.integration, requires_db]

REF = referrer(10)
OTHER = referrer(11)
PENDING = referrer(12)


def start_body(key: str = "k1", subject: str = "About the role") -> dict[str, str]:
    return {"subject": subject, "body": "Hello HL", "post_key": key}


def post_body(body: str, key: str) -> dict[str, str]:
    return {"body": body, "post_key": key}


@pytest.fixture
def identity() -> FakeIdentity:
    return FakeIdentity(
        standings={
            REF.account_id: ApprovalState.APPROVED,
            OTHER.account_id: ApprovalState.APPROVED,
            PENDING.account_id: ApprovalState.PENDING_APPROVAL,
        }
    )


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock()


@pytest.fixture
def committed() -> list[MessageCommitted]:
    return []


@pytest.fixture
def svc(
    db_session: AsyncSession,
    identity: FakeIdentity,
    clock: FixedClock,
    committed: list[MessageCommitted],
) -> ReferrerThreadService:
    async def record(event: MessageCommitted) -> None:
        committed.append(event)

    return ReferrerThreadService(db_session, identity, clock, after_commit=record)


async def count(db: AsyncSession, model: Any, owner: uuid.UUID) -> int:
    """Rows of ``model`` on Threads owned by ``owner``, so other data never matters."""
    owned = select(ReferrerThread.id).where(ReferrerThread.referrer_account_id == owner)
    if model is ReferrerThread:
        query = select(func.count()).select_from(model).where(model.referrer_account_id == owner)
    else:
        query = select(func.count()).select_from(model).where(model.thread_id.in_(owned))
    return int(await db.scalar(query) or 0)


async def test_starts_on_both_anchors_with_events(
    svc: ReferrerThreadService, db_session: AsyncSession, committed: list[MessageCommitted]
) -> None:
    job_id = (await make_job(db_session, posted_by=REF.account_id)).id
    on_job = await svc.start_for_job(
        session=REF, job_id=job_id, payload={**start_body(), "author_label": "HL"}
    )
    assert on_job.thread.referral_job_id == job_id
    assert on_job.thread.referrer_account_id == REF.account_id
    assert on_job.message.author_label == "Referrer"
    on_account = await svc.start_for_account(session=REF, account_id=None, payload=start_body("k2"))
    assert on_account.thread.referral_job_id is None
    by_hl = await svc.start_for_account(
        session=ADMIN, account_id=REF.account_id, payload=start_body("k3")
    )
    assert by_hl.message.author_label == "HL"
    assert by_hl.thread.referrer_account_id == REF.account_id
    by_hl_job = await svc.start_for_job(session=ADMIN, job_id=job_id, payload=start_body("k4"))
    assert by_hl_job.thread.referrer_account_id == REF.account_id
    events = (
        await db_session.scalars(
            select(ReferrerThreadEvent).where(
                ReferrerThreadEvent.thread_id.in_(
                    [on_job.thread.id, on_account.thread.id, by_hl.thread.id, by_hl_job.thread.id]
                )
            )
        )
    ).all()
    assert len(events) == 4 and {e.event_type.value for e in events} == {"Thread_Started"}
    assert len(committed) == 4


async def test_every_job_status_is_allowed(
    svc: ReferrerThreadService, db_session: AsyncSession
) -> None:
    for i, status in enumerate(JobStatus):
        job_id = (await make_job(db_session, posted_by=REF.account_id, status=status)).id
        await svc.start_for_job(session=REF, job_id=job_id, payload=start_body(f"k{i}"))


async def test_job_lookup_rules(svc: ReferrerThreadService, db_session: AsyncSession) -> None:
    foreign_id = (await make_job(db_session, posted_by=OTHER.account_id)).id
    hl_job_id = (
        await make_job(db_session, posted_by=ADMIN.account_id, source=JobSource.HL_POSTED)
    ).id
    for job_id in (foreign_id, hl_job_id, uuid.uuid4()):
        with pytest.raises(NotFound) as caught:
            await svc.start_for_job(session=REF, job_id=job_id, payload=start_body())
        assert caught.value.message == "Not found."
    with pytest.raises(ValidationFailed) as invalid:
        await svc.start_for_job(session=ADMIN, job_id=hl_job_id, payload=start_body())
    assert invalid.value.fields == ["job_id"]
    with pytest.raises(ValidationFailed):
        await svc.list_for_job(session=ADMIN, job_id=hl_job_id)
    with pytest.raises(NotFound):
        await svc.start_for_job(session=ADMIN, job_id=uuid.uuid4(), payload=start_body())
    with pytest.raises(NotFound):
        await svc.start_for_account(session=ADMIN, account_id=uuid.uuid4(), payload=start_body())
    assert await count(db_session, ReferrerThread, REF.account_id) == 0
    assert await count(db_session, ReferrerThread, ADMIN.account_id) == 0


async def test_non_approved_referrer_reads_but_never_writes(
    svc: ReferrerThreadService, db_session: AsyncSession, identity: FakeIdentity
) -> None:
    job_id = (await make_job(db_session, posted_by=PENDING.account_id)).id
    thread_id = (
        await svc.start_for_job(session=ADMIN, job_id=job_id, payload=start_body())
    ).thread.id
    # The standing check runs before the job lookup, even for a missing job.
    for call in (
        svc.start_for_job(session=PENDING, job_id=uuid.uuid4(), payload=start_body()),
        svc.start_for_account(session=PENDING, account_id=None, payload=start_body()),
        svc.post(session=PENDING, thread_id=thread_id, payload=post_body("x", "p")),
    ):
        with pytest.raises(ThreadReferrerNotApproved):
            await call
    assert (await svc.read(session=PENDING, thread_id=thread_id)).messages
    assert [t.id for t in (await svc.list_own(session=PENDING)).threads] == [thread_id]
    identity.available = False
    with pytest.raises(DependencyUnavailable):
        await svc.post(session=REF, thread_id=thread_id, payload=post_body("x", "p"))


async def test_isolation_and_candidate_rejection(
    svc: ReferrerThreadService, db_session: AsyncSession
) -> None:
    thread_id = (
        await svc.start_for_account(session=OTHER, account_id=None, payload=start_body())
    ).thread.id
    for call in (
        svc.read(session=REF, thread_id=thread_id),
        svc.read(session=REF, thread_id=uuid.uuid4()),
        svc.post(session=REF, thread_id=thread_id, payload=post_body("x", "p")),
    ):
        with pytest.raises(NotFound):
            await call
    assert (await svc.list_own(session=REF)).threads == []
    for forbidden in (
        svc.read(session=CANDIDATE, thread_id=thread_id),
        svc.list_own(session=CANDIDATE),
        svc.start_for_account(session=CANDIDATE, account_id=None, payload=start_body()),
        svc.events(session=REF, thread_id=thread_id),
    ):
        with pytest.raises(Forbidden):
            await forbidden
    with pytest.raises(Forbidden):
        await svc.start_for_account(
            session=REF, account_id=None, payload={**start_body(), "candidate_record_id": "x"}
        )
    with pytest.raises(ValidationFailed) as caught:
        await svc.start_for_account(
            session=REF, account_id=None, payload={**start_body("z"), "recipients": ["x"]}
        )
    assert caught.value.fields == ["recipients"]


async def test_posts_order_idempotency_events_and_paging(
    svc: ReferrerThreadService,
    db_session: AsyncSession,
    clock: FixedClock,
    committed: list[MessageCommitted],
) -> None:
    thread_id = (
        await svc.start_for_account(session=REF, account_id=None, payload=start_body())
    ).thread.id
    for i in range(4):
        clock.advance(timedelta(seconds=1))
        session = ADMIN if i % 2 else REF
        await svc.post(
            session=session, thread_id=thread_id, payload=post_body(f"<i>{i}</i> مرحبا", f"p{i}")
        )
    again = await svc.post(session=REF, thread_id=thread_id, payload=post_body("changed", "p0"))
    assert again.body == "<i>0</i> مرحبا"
    assert len(committed) == 5
    page = await svc.read(session=REF, thread_id=thread_id, page_size=3)
    assert [m.position for m in page.messages] == [1, 2, 3] and page.next_cursor
    rest = await svc.read(session=REF, thread_id=thread_id, cursor=page.next_cursor)
    assert [m.position for m in rest.messages] == [4, 5] and rest.next_cursor is None
    assert [m.author_label for m in [*page.messages, *rest.messages]] == [
        "Referrer",
        "Referrer",
        "HL",
        "Referrer",
        "HL",
    ]
    events = await svc.events(session=ADMIN, thread_id=thread_id, page_size=4)
    assert [e.event_type.value for e in events.events] == ["Thread_Started"] + [
        "Thread_Message_Posted"
    ] * 3
    more = await svc.events(session=ADMIN, thread_id=thread_id, page_token=events.next_page_token)
    assert len(more.events) == 1 and more.next_page_token is None
    assert await count(db_session, ReferrerThreadEvent, REF.account_id) == 5


@pytest.fixture
async def committing() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


async def test_concurrent_posts_get_distinct_positions(
    committing: async_sessionmaker[AsyncSession], identity: FakeIdentity
) -> None:
    async with committing() as db:
        thread_id = (
            await ReferrerThreadService(db, identity).start_for_account(
                session=REF, account_id=None, payload=start_body("start")
            )
        ).thread.id
    try:

        async def one(i: int) -> None:
            async with committing() as db:
                await ReferrerThreadService(db, identity).post(
                    session=ADMIN if i % 2 else REF,
                    thread_id=thread_id,
                    payload=post_body(f"m{i}", f"concurrent-{i}"),
                )

        await asyncio.gather(*(one(i) for i in range(8)))
        async with committing() as db:
            positions = (
                await db.scalars(
                    select(ReferrerThreadMessage.position)
                    .where(ReferrerThreadMessage.thread_id == thread_id)
                    .order_by(ReferrerThreadMessage.position)
                )
            ).all()
            assert list(positions) == list(range(1, 10))
            events = await db.scalar(
                select(func.count())
                .select_from(ReferrerThreadEvent)
                .where(ReferrerThreadEvent.thread_id == thread_id)
            )
            assert events == 9
    finally:
        async with committing() as db:
            await db.execute(
                delete(ReferrerThreadEvent).where(ReferrerThreadEvent.thread_id == thread_id)
            )
            await db.execute(
                delete(ReferrerThreadMessage).where(ReferrerThreadMessage.thread_id == thread_id)
            )
            await db.execute(delete(ReferrerThread).where(ReferrerThread.id == thread_id))
            await db.commit()


async def test_job_status_history_is_untouched(
    svc: ReferrerThreadService, db_session: AsyncSession
) -> None:
    from app.models.job_status_history import JobStatusHistory

    job = await make_job(db_session, posted_by=REF.account_id)
    history = select(func.count()).select_from(JobStatusHistory)
    before = await db_session.scalar(history)
    await svc.start_for_job(session=REF, job_id=job.id, payload=start_body())
    assert await db_session.scalar(history) == before
    assert isinstance(job, Job)
