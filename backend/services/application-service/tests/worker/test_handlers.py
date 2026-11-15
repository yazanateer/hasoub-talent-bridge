"""WorkHandler: the nudge email path end to end (8.4, 8.8-8.11, NFR 1.1, 1.2)."""

import asyncio
import uuid

import pytest

from app.clients.identity import Recipient
from app.models.enums import ApplicationStatus
from app.worker.queue import WorkItem, WorkKind
from tests.conftest import Env, requires_db
from tests.fakes import candidate

pytestmark = [pytest.mark.integration, requires_db]

S = ApplicationStatus


async def _due(env: Env) -> tuple[uuid.UUID, WorkItem]:
    me = candidate()
    env.identity.contacts[me.account_id] = Recipient(email="c@example.com", locale="he")
    job = env.jobs.add(title="QA Engineer", company_name="Initech")
    application_id = await env.new_application(me, S.SUBMITTED, job_id=job.id)
    env.clock.advance(days=7)
    return application_id, WorkItem(WorkKind.NUDGE_EMAIL, application_id, 1)


async def test_nudge_email_calls_the_notifier_with_job_and_contact(env: Env) -> None:
    application_id, item = await _due(env)

    await env.handler().handle(item)

    (call,) = env.notifier.calls
    assert call["application_id"] == application_id and call["cycle"] == 1
    assert call["job_title"] == "QA Engineer" and call["company_name"] == "Initech"
    assert call["recipient"] == Recipient(email="c@example.com", locale="he")
    row = await env.row(application_id)
    assert row.nudge_email_sent_at == env.clock.now and row.nudge_email_attempts == 0
    # The contact came from identity-service and is stored nowhere.
    assert not {c.name for c in row.__table__.columns} & {"email", "locale", "preferred_locale"}


async def test_duplicate_item_sends_one_email(env: Env) -> None:
    application_id, item = await _due(env)
    handler = env.handler()
    await handler.handle(item)
    await handler.handle(item)
    assert len(env.notifier.calls) == 1


async def test_two_workers_racing_record_one_send(env: Env) -> None:
    application_id, item = await _due(env)
    await asyncio.gather(env.handler().handle(item), env.handler().handle(item))
    row = await env.row(application_id)
    assert row.nudge_email_sent_at is not None and row.nudge_email_attempts == 0


async def test_failure_increments_attempts_until_the_cap(env: Env) -> None:
    application_id, item = await _due(env)
    env.notifier.fail = True
    handler = env.handler(nudge_max_attempts=2)

    for expected in (1, 2, 2, 2):
        await handler.handle(item)
        row = await env.row(application_id)
        assert row.nudge_email_attempts == expected and row.nudge_email_sent_at is None
    assert len(env.notifier.calls) == 2  # past the cap nothing is attempted


async def test_item_for_an_older_cycle_is_ignored(env: Env) -> None:
    application_id, item = await _due(env)
    await env.handler().handle(WorkItem(WorkKind.NUDGE_EMAIL, application_id, 0))
    await env.handler().handle(WorkItem(WorkKind.NUDGE_EMAIL, application_id, 2))
    await env.handler().handle(WorkItem(WorkKind.NUDGE_EMAIL, uuid.uuid4(), 1))
    assert env.notifier.calls == []
    assert (await env.row(application_id)).nudge_email_sent_at is None


async def test_status_change_during_the_send_is_not_overwritten(env: Env) -> None:
    """The row is re-verified under the lock after the peer calls."""
    me = candidate()
    env.identity.contacts[me.account_id] = Recipient(email="c@example.com", locale="en")
    application_id = await env.new_application(me, S.SUBMITTED)
    env.clock.advance(days=7)

    class ChangingNotifier:
        async def send_nudge(self, **_: object):  # type: ignore[no-untyped-def]
            from app.services.notifications import NudgeOutcome

            await env.report(me, application_id, S.INTERVIEWING)
            return NudgeOutcome(sent=True)

    await env.handler(notifier=ChangingNotifier()).handle(
        WorkItem(WorkKind.NUDGE_EMAIL, application_id, 1)
    )
    row = await env.row(application_id)
    assert row.status is S.INTERVIEWING and row.nudge_email_sent_at is None
