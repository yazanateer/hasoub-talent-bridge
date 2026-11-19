"""Erasure of Candidate_Thread data (threads 15.16, 18.1 to 18.9)."""

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.candidate_thread import CandidateThread, CandidateThreadMessage
from app.models.enums import DeletionStatus
from app.models.thread_notification import (
    ThreadNotificationPendingMessage,
    ThreadNotificationState,
)
from app.services.errors import NotFound
from app.services.thread_hooks import CandidateThreadHooks
from app.services.threads import ThreadService
from app.services.timeline import TimelineService
from tests.conftest import requires_db
from tests.factories import ADMIN, NOW, candidate, settings
from tests.services.test_erasure import Env

pytestmark = [pytest.mark.integration, requires_db]

MARK = "THREAD-ERASE-MARK"


async def seed_threads(env: Env, rid: uuid.UUID, account: str) -> uuid.UUID:
    svc = ThreadService(env.db, env.clock, hooks=CandidateThreadHooks(settings()))
    tid = (
        await svc.start(
            session=ADMIN,
            record_id=rid,
            payload={"subject": f"S {MARK}", "body": f"B {MARK}", "post_key": "k"},
        )
    ).thread.id
    reply = await svc.post(
        session=candidate(account),
        record_id=None,
        thread_id=tid,
        payload={"body": f"R {MARK}", "post_key": "r"},
    )
    # An open window with a collected Message, already past its end (18.3).
    state = ThreadNotificationState(
        id=uuid.uuid4(),
        thread_id=tid,
        recipient_account_id="admin-1",
        recipient_role="admin",
        window_started_at=NOW - timedelta(hours=1),
        window_ends_at=NOW - timedelta(minutes=30),
        collected_count=1,
        updated_at=NOW,
    )
    env.db.add(state)
    await env.db.flush()
    env.db.add(ThreadNotificationPendingMessage(state_id=state.id, message_id=reply.id))
    await env.db.commit()
    return tid


async def count(db: AsyncSession, model: type) -> int:
    return int(await db.scalar(select(func.count()).select_from(model)) or 0)


async def thread_dump(db: AsyncSession, rid: uuid.UUID) -> str:
    rows = await db.execute(
        text(
            "SELECT row_to_json(t)::text FROM candidate_timeline_entry t WHERE record_id = :rid "
            "UNION ALL SELECT row_to_json(t)::text FROM erasure_tombstone t WHERE record_id = :rid "
            "UNION ALL SELECT row_to_json(t)::text FROM candidate_thread t "
            "WHERE candidate_record_id = :rid"
        ),
        {"rid": rid},
    )
    return "\n".join(r[0] for r in rows)


async def test_erasure_removes_threads_messages_and_windows(db_session: AsyncSession) -> None:
    env = Env(db_session)
    rid, req = await env.seed(account="me")
    tid = await seed_threads(env, rid, "me")
    other_rid, _ = await env.seed(account="someone-else")
    other_tid = await seed_threads(env, other_rid, "someone-else")

    done = await env.erasure.fulfil(session=ADMIN, request_id=req)
    assert done.status is DeletionStatus.COMPLETED

    assert await db_session.get(CandidateThread, tid) is None
    remaining = await db_session.scalars(
        select(CandidateThreadMessage.thread_id).where(CandidateThreadMessage.thread_id == tid)
    )
    assert remaining.all() == []
    states = await db_session.scalars(
        select(ThreadNotificationState).where(ThreadNotificationState.thread_id == tid)
    )
    assert states.all() == []
    # No subject, body or the Candidate's account id survives (18.4, 18.7).
    dumped = await thread_dump(db_session, rid)
    assert MARK not in dumped and '"actor_id": "me"' not in dumped.replace(" ", "")
    # The other record's threads are untouched.
    assert await db_session.get(CandidateThread, other_tid) is not None

    # Every thread endpoint is not-found afterwards (18.2).
    svc = ThreadService(db_session, env.clock)
    for call in (
        svc.list_threads(session=ADMIN, record_id=rid),
        svc.read(session=ADMIN, record_id=rid, thread_id=tid),
        svc.post(
            session=ADMIN, record_id=rid, thread_id=tid, payload={"body": "x", "post_key": "z"}
        ),
        svc.list_threads(session=candidate("me"), record_id=None),
    ):
        with pytest.raises(NotFound):
            await call


async def test_repeated_fulfil_is_idempotent(db_session: AsyncSession) -> None:
    env = Env(db_session)
    rid, req = await env.seed(account="me")
    await seed_threads(env, rid, "me")
    await env.erasure.fulfil(session=ADMIN, request_id=req)
    before = await count(db_session, CandidateThreadMessage)
    again = await env.erasure.retry(session=ADMIN, request_id=req)
    assert again.status is DeletionStatus.COMPLETED
    assert await count(db_session, CandidateThreadMessage) == before


async def test_record_without_threads_erases_cleanly(db_session: AsyncSession) -> None:
    env = Env(db_session)
    _, req = await env.seed(account="me")
    assert (await env.erasure.fulfil(session=ADMIN, request_id=req)).status is (
        DeletionStatus.COMPLETED
    )


async def test_a_fault_rolls_the_thread_part_back_too(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = Env(db_session)
    rid, req = await env.seed(account="me")
    tid = await seed_threads(env, rid, "me")

    async def broken(*_: object, **__: object) -> None:
        raise RuntimeError("database fault")

    monkeypatch.setattr(TimelineService, "scrub_for_erasure", broken)
    with pytest.raises(RuntimeError):
        await env.erasure.fulfil(session=ADMIN, request_id=req)
    assert await db_session.get(CandidateThread, tid) is not None
    states = await db_session.scalars(
        select(ThreadNotificationState).where(ThreadNotificationState.thread_id == tid)
    )
    assert len(states.all()) == 1
