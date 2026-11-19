"""Candidate_Thread notification policy and batching (threads 14.1, 14.2, 14.5, 14.6,
14.12, 14.13, 15.1 to 15.5, 15.10, 15.12, 15.13, 15.15), driven by an injectable clock
against committed data that each test removes afterwards."""

import asyncio
import os
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.clients.identity import HlRecipient, IdentityUnavailableError
from app.models.candidate_record import CandidateRecord
from app.models.candidate_thread import CandidateThread, CandidateThreadMessage
from app.models.thread_notification import ThreadNotificationState
from app.services.session import Session
from app.services.thread_notifications import EmailKind, ThreadEmail, ThreadNotificationPolicy
from app.services.threads import MessageCommitted, ThreadService
from tests.conftest import requires_db
from tests.factories import ADMIN, NOW, OTHER_ADMIN, candidate, make_record
from tests.fakes.recording import FixedClock

pytestmark = [pytest.mark.integration, requires_db]

WINDOW = timedelta(minutes=30)


class FakeHl:
    def __init__(self) -> None:
        self.admins = [
            HlRecipient("admin-1", "a1@example.com", "en"),
            HlRecipient("admin-2", "a2@example.com", "he"),
        ]
        self.available = True

    async def list_hl_recipients(self) -> list[HlRecipient]:
        if not self.available:
            raise IdentityUnavailableError("down")
        return list(self.admins)


class RecordingNotifier:
    def __init__(self) -> None:
        self.sent: list[ThreadEmail] = []

    async def send(self, email: ThreadEmail) -> None:
        self.sent.append(email)


class Env:
    def __init__(self, maker: async_sessionmaker[AsyncSession]) -> None:
        self.maker = maker
        self.clock = FixedClock(NOW)
        self.identity = FakeHl()
        self.notifier = RecordingNotifier()
        self.policy = self.make_policy()
        self.account = f"cand-{uuid.uuid4().hex[:8]}"
        self.record_id: uuid.UUID | None = None

    def make_policy(self) -> ThreadNotificationPolicy:
        return ThreadNotificationPolicy(
            sessionmaker=self.maker,
            identity=self.identity,
            notifier=self.notifier,
            window=WINDOW,
            link_base_url="http://frontend.test",
            clock=self.clock,
        )

    def me(self) -> Session:
        return candidate(self.account)

    async def start(self, session: Session, key: str = "s") -> uuid.UUID:
        if self.record_id is None:
            async with self.maker() as db:
                self.record_id = (await make_record(db, account=self.account)).id
        async with self.maker() as db:
            result = await ThreadService(db, self.clock, after_commit=self.policy.on_message).start(
                session=session,
                record_id=None if session.role.value == "Candidate" else self.record_id,
                payload={"subject": "Interview", "body": "secret body", "post_key": key},
            )
        return result.thread.id

    async def post(self, thread_id: uuid.UUID, session: Session, key: str) -> None:
        async with self.maker() as db:
            await ThreadService(db, self.clock, after_commit=self.policy.on_message).post(
                session=session,
                record_id=None if session.role.value == "Candidate" else self.record_id,
                thread_id=thread_id,
                payload={"body": "secret body", "post_key": key},
            )

    def kinds(self, recipient: str) -> list[tuple[EmailKind, int | None]]:
        return [
            (e.kind, e.message_count)
            for e in self.notifier.sent
            if e.recipient_account_id == recipient
        ]


@pytest.fixture
async def env() -> AsyncIterator[Env]:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    environment = Env(async_sessionmaker(engine, expire_on_commit=False))
    try:
        yield environment
    finally:
        if environment.record_id is not None:
            async with environment.maker() as db:
                threads = select(CandidateThread.id).where(
                    CandidateThread.candidate_record_id == environment.record_id
                )
                await db.execute(
                    delete(ThreadNotificationState).where(
                        ThreadNotificationState.thread_id.in_(threads)
                    )
                )
                await db.execute(
                    delete(CandidateThreadMessage).where(
                        CandidateThreadMessage.thread_id.in_(threads)
                    )
                )
                await db.execute(
                    delete(CandidateThread).where(
                        CandidateThread.candidate_record_id == environment.record_id
                    )
                )
                await db.execute(
                    delete(CandidateRecord).where(CandidateRecord.id == environment.record_id)
                )
                await db.commit()
        await engine.dispose()


async def test_hl_message_notifies_only_the_candidate(env: Env) -> None:
    thread_id = await env.start(ADMIN)
    (email,) = env.notifier.sent
    assert (email.recipient_account_id, email.recipient_role) == (env.account, "candidate")
    assert email.kind is EmailKind.IMMEDIATE and email.author_label == "HL"
    assert email.link == f"http://frontend.test/candidate/threads/{thread_id}"
    assert "secret" not in repr(email)


async def test_candidate_message_notifies_every_active_admin(env: Env) -> None:
    thread_id = await env.start(env.me())
    assert sorted(e.recipient_account_id for e in env.notifier.sent) == ["admin-1", "admin-2"]
    assert env.notifier.sent[0].link == (
        f"http://frontend.test/admin/candidates/{env.record_id}/threads/{thread_id}"
    )


async def test_hl_author_is_excluded_and_other_admins_are_not_notified(env: Env) -> None:
    thread_id = await env.start(env.me())
    env.notifier.sent.clear()
    await env.post(thread_id, OTHER_ADMIN, "x")
    assert [e.recipient_account_id for e in env.notifier.sent] == [env.account]


async def test_batching_digest_quiet_close_and_conservation(env: Env) -> None:
    thread_id = await env.start(ADMIN)
    for i in range(3):
        env.clock.advance(timedelta(minutes=3))
        await env.post(thread_id, ADMIN, f"p{i}")
    assert env.kinds(env.account) == [(EmailKind.IMMEDIATE, None)]
    env.clock.advance(WINDOW)
    assert await env.policy.dispatch_due() == 1
    assert env.kinds(env.account)[-1] == (EmailKind.DIGEST, 3)
    assert sum(c or 1 for _, c in env.kinds(env.account)) == 4
    env.clock.advance(WINDOW)
    assert await env.policy.dispatch_due() == 0
    await env.post(thread_id, ADMIN, "later")
    assert env.kinds(env.account)[-1] == (EmailKind.IMMEDIATE, None)


async def test_restart_and_two_instances_send_one_digest(env: Env) -> None:
    thread_id = await env.start(ADMIN)
    await env.post(thread_id, ADMIN, "p")
    env.clock.advance(WINDOW * 4)
    sent = await asyncio.gather(env.policy.dispatch_due(), env.make_policy().dispatch_due())
    assert sum(sent) == 1
    assert [k for k, _ in env.kinds(env.account)].count(EmailKind.DIGEST) == 1


async def test_simultaneous_first_messages_send_one_immediate(env: Env) -> None:
    thread_id = await env.start(ADMIN)
    env.clock.advance(WINDOW * 2)
    await env.policy.dispatch_due()
    env.notifier.sent.clear()
    await asyncio.gather(*(env.post(thread_id, ADMIN, f"c{i}") for i in range(4)))
    assert env.kinds(env.account) == [(EmailKind.IMMEDIATE, None)]
    env.clock.advance(WINDOW)
    await env.policy.dispatch_due()
    assert env.kinds(env.account)[-1] == (EmailKind.DIGEST, 3)


async def test_no_admins_or_identity_down_never_fails_the_post(env: Env) -> None:
    env.identity.admins = []
    thread_id = await env.start(env.me())
    env.identity.available = False
    await env.post(thread_id, env.me(), "still")
    assert env.notifier.sent == []


async def test_erased_record_notifies_nobody(env: Env) -> None:
    thread_id = await env.start(env.me())
    env.notifier.sent.clear()
    async with env.maker() as db:
        await db.execute(
            update(CandidateRecord).where(CandidateRecord.id == env.record_id).values(erased_at=NOW)
        )
        await db.commit()
    assert env.record_id is not None
    await env.policy.on_message(
        MessageCommitted(
            thread_id=thread_id,
            message_id=uuid.uuid4(),
            record_id=env.record_id,
            author_account_id="admin-1",
            author_label="HL",
        )
    )
    assert env.notifier.sent == []
