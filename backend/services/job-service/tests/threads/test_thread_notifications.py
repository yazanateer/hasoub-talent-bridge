"""Referrer_Thread notification policy and batching (threads 14.3 to 14.6, 14.8, 14.12,
15.1 to 15.5, 15.10, 15.12, 15.13, 15.15), driven by an injectable clock against
committed data that each test removes afterwards."""

import asyncio
import os
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.clients.identity import HlRecipient
from app.models.referrer_thread import (
    ReferrerThread,
    ReferrerThreadEvent,
    ReferrerThreadMessage,
)
from app.models.thread_notification import ReferrerThreadNotificationState
from app.services.referrer_threads import ReferrerThreadService
from app.services.session import ApprovalState
from app.services.thread_notifications import (
    EmailKind,
    ThreadEmail,
    ThreadNotificationPolicy,
)
from tests.conftest import requires_db
from tests.factories import ADMIN, OTHER_ADMIN, FakeIdentity, FixedClock, referrer

pytestmark = [pytest.mark.integration, requires_db]

REF = referrer(20)
WINDOW = timedelta(minutes=30)


class RecordingNotifier:
    def __init__(self) -> None:
        self.sent: list[ThreadEmail] = []

    async def send(self, email: ThreadEmail) -> None:
        self.sent.append(email)


class Env:
    def __init__(self, maker: async_sessionmaker[AsyncSession]) -> None:
        self.maker = maker
        self.clock = FixedClock()
        self.identity = FakeIdentity(
            standings={REF.account_id: ApprovalState.APPROVED},
            admins=[
                HlRecipient(ADMIN.account_id, "a1@example.com", "en"),
                HlRecipient(OTHER_ADMIN.account_id, "a2@example.com", "ar"),
            ],
        )
        self.notifier = RecordingNotifier()
        self.policy = self.make_policy()
        self.threads: list[uuid.UUID] = []

    def make_policy(self) -> ThreadNotificationPolicy:
        return ThreadNotificationPolicy(
            sessionmaker=self.maker,
            identity=self.identity,
            notifier=self.notifier,
            window=WINDOW,
            link_base_url="http://frontend.test",
            clock=self.clock,
        )

    def service(self, db: AsyncSession) -> ReferrerThreadService:
        return ReferrerThreadService(
            db, self.identity, self.clock, after_commit=self.policy.on_message
        )

    async def start(self) -> uuid.UUID:
        async with self.maker() as db:
            result = await self.service(db).start_for_account(
                session=REF,
                account_id=None,
                payload={"subject": "Question <b>x</b>", "body": "secret", "post_key": "s"},
            )
        self.threads.append(result.thread.id)
        return result.thread.id

    async def post(self, thread_id: uuid.UUID, session: object, key: str) -> None:
        async with self.maker() as db:
            await self.service(db).post(
                session=session,  # type: ignore[arg-type]
                thread_id=thread_id,
                payload={"body": "secret body", "post_key": key},
            )

    def kinds(self, recipient: uuid.UUID) -> list[tuple[EmailKind, int | None]]:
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
        async with environment.maker() as db:
            for model in (ReferrerThreadEvent, ReferrerThreadMessage):
                await db.execute(delete(model).where(model.thread_id.in_(environment.threads)))
            await db.execute(
                delete(ReferrerThreadNotificationState).where(
                    ReferrerThreadNotificationState.thread_id.in_(environment.threads)
                )
            )
            await db.execute(
                delete(ReferrerThread).where(ReferrerThread.id.in_(environment.threads))
            )
            await db.commit()
        await engine.dispose()


async def test_referrer_message_notifies_every_admin_immediately(env: Env) -> None:
    thread_id = await env.start()
    assert sorted(e.recipient_account_id for e in env.notifier.sent) == sorted(
        [ADMIN.account_id, OTHER_ADMIN.account_id]
    )
    email = env.notifier.sent[0]
    assert email.kind is EmailKind.IMMEDIATE and email.author_label == "Referrer"
    assert email.link == f"http://frontend.test/admin/referrer-threads/{thread_id}"
    assert "secret" not in repr(email)


async def test_hl_message_notifies_only_the_referrer(env: Env) -> None:
    thread_id = await env.start()
    env.notifier.sent.clear()
    await env.post(thread_id, ADMIN, "h1")
    assert [(e.recipient_account_id, e.recipient_role) for e in env.notifier.sent] == [
        (REF.account_id, "referrer")
    ]
    assert env.notifier.sent[0].link == f"http://frontend.test/referrer/threads/{thread_id}"


async def test_window_collects_then_one_digest_then_quiet_close(env: Env) -> None:
    thread_id = await env.start()  # Immediate to both admins, windows open.
    for i in range(3):
        env.clock.advance(timedelta(minutes=5))
        await env.post(thread_id, REF, f"r{i}")
    assert env.kinds(ADMIN.account_id) == [(EmailKind.IMMEDIATE, None)]
    assert await env.policy.dispatch_due() == 0  # not yet due
    env.clock.advance(WINDOW)
    assert await env.policy.dispatch_due() == 2  # one digest per admin
    assert env.kinds(ADMIN.account_id)[-1] == (EmailKind.DIGEST, 3)
    # Conservation: 1 immediate + 3 in the digest = 4 Messages addressed (15.13).
    assert sum(c or 1 for _, c in env.kinds(ADMIN.account_id)) == 4
    # The next window ends empty: closed with no email; the next Message is Immediate.
    env.clock.advance(WINDOW)
    assert await env.policy.dispatch_due() == 0
    await env.post(thread_id, REF, "after")
    assert env.kinds(ADMIN.account_id)[-1] == (EmailKind.IMMEDIATE, None)


async def test_restart_dispatches_overdue_windows_once_across_instances(env: Env) -> None:
    thread_id = await env.start()
    await env.post(thread_id, REF, "r1")
    env.clock.advance(WINDOW * 3)
    # Two "instances" after a restart race for the same due windows.
    second = env.make_policy()
    sent = await asyncio.gather(env.policy.dispatch_due(), second.dispatch_due())
    assert sum(sent) == 2
    digests = [e for e in env.notifier.sent if e.kind is EmailKind.DIGEST]
    assert len(digests) == 2 and len({e.recipient_account_id for e in digests}) == 2
    assert await env.policy.dispatch_due() == 0


async def test_simultaneous_first_messages_send_one_immediate(env: Env) -> None:
    thread_id = await env.start()
    env.clock.advance(WINDOW * 2)
    await env.policy.dispatch_due()  # close the start's windows quietly
    env.notifier.sent.clear()
    await asyncio.gather(*(env.post(thread_id, REF, f"c{i}") for i in range(4)))
    assert env.kinds(ADMIN.account_id) == [(EmailKind.IMMEDIATE, None)]
    env.clock.advance(WINDOW)
    await env.policy.dispatch_due()
    assert env.kinds(ADMIN.account_id)[-1] == (EmailKind.DIGEST, 3)


async def test_separate_state_per_thread_and_recipient(env: Env) -> None:
    first = await env.start()
    async with env.maker() as db:
        result = await env.service(db).start_for_account(
            session=REF,
            account_id=None,
            payload={"subject": "Other", "body": "b", "post_key": "s2"},
        )
    env.threads.append(result.thread.id)
    immediates = [e for e in env.notifier.sent if e.kind is EmailKind.IMMEDIATE]
    assert {e.thread_id for e in immediates} == {first, result.thread.id}
    async with env.maker() as db:
        states = (
            await db.scalars(
                select(ReferrerThreadNotificationState).where(
                    ReferrerThreadNotificationState.thread_id.in_(env.threads)
                )
            )
        ).all()
    assert len(states) == 4  # two threads x two admins


async def test_no_admin_and_identity_failure_never_fail_the_post(env: Env) -> None:
    env.identity.admins = []
    thread_id = await env.start()
    assert env.notifier.sent == []
    # A notifier that fails never fails the committed post (14.10).
    env.identity.admins = [HlRecipient(ADMIN.account_id, "a@example.com", "en")]

    class Exploding(RecordingNotifier):
        async def send(self, email: ThreadEmail) -> None:
            raise RuntimeError("smtp down")

    env.notifier = Exploding()
    env.policy = env.make_policy()
    await env.post(thread_id, REF, "still-ok")
    async with env.maker() as db:
        count = len(
            (
                await db.scalars(
                    select(ReferrerThreadMessage).where(
                        ReferrerThreadMessage.thread_id == thread_id
                    )
                )
            ).all()
        )
    assert count == 2
