"""The 7 and 14 day thresholds (Requirement 8), with a settable clock."""

import logging
import uuid

import pytest
from shared.email.engine import DeliveryEngine
from shared.email.interface import OutcomeKind
from shared.email.templates import TemplateRenderer

from app.clients.identity import Recipient
from app.models.enums import ApplicationStatus
from app.services.applications import AdminFilters
from app.services.email_delivery import SqlDeliveryStore
from app.services.notifications import EmailNudgeNotifier
from app.services.sweep import SweepResult
from app.worker.queue import LocalQueue, WorkItem, WorkKind
from tests.conftest import Env, requires_db
from tests.fakes import CapturingSender, admin, candidate

pytestmark = [pytest.mark.integration, requires_db]

S = ApplicationStatus
ADDRESS = "dana.haddad@example.com"


async def _submitted(env: Env, *, locale: str = "ar") -> tuple[uuid.UUID, uuid.UUID]:
    me = candidate()
    env.identity.contacts[me.account_id] = Recipient(email=ADDRESS, locale=locale)
    job = env.jobs.add(title="Data Engineer", company_name="Globex")
    application_id = await env.new_application(me, S.SUBMITTED, job_id=job.id)
    return application_id, me.account_id


def _email_notifier(env: Env, sender: CapturingSender, *, dedup: int = 600) -> EmailNudgeNotifier:
    engine = DeliveryEngine(
        sender=sender,
        renderer=TemplateRenderer(),
        store=SqlDeliveryStore(env.sessionmaker),
        max_attempts=1,
        dedup_window_seconds=dedup,
    )
    return EmailNudgeNotifier(engine, link_base_url="http://localhost:5173")


async def test_nothing_happens_before_the_first_threshold(env: Env) -> None:
    application_id, _ = await _submitted(env)
    env.clock.advance(days=6, hours=23)

    assert await env.sweep().run_once() == SweepResult()

    assert env.queue.items == []
    row = await env.row(application_id)
    assert row.nudge_email_sent_at is None and row.needs_attention is False


async def test_seven_days_sends_one_email_through_the_queue_and_worker(env: Env) -> None:
    application_id, _ = await _submitted(env, locale="ar")
    sender = CapturingSender()
    queue = LocalQueue()
    await queue.start(env.handler(notifier=_email_notifier(env, sender)).handle)
    sweep = env.sweep(enqueue=queue.enqueue)
    env.clock.advance(days=7)

    result = await sweep.run_once()
    await queue.join()

    assert result == SweepResult(emails_enqueued=1)
    (message,) = sender.messages
    assert message.recipient_email == ADDRESS
    assert message.locale == "ar" and message.direction == "rtl"
    assert "Data Engineer" in message.body and "Globex" in message.body
    assert "http://localhost:5173/candidate/applications" in message.body
    row = await env.row(application_id)
    assert row.nudge_email_sent_at == env.clock.now
    assert row.status is S.SUBMITTED and row.needs_attention is False
    assert len(await env.timeline(application_id)) == 2  # an email is not a transition

    # A second tick, a third, and a duplicate queue item: still one email (8.4, 8.11).
    for _ in range(2):
        env.clock.advance(hours=1)
        assert await sweep.run_once() == SweepResult()
    await queue.enqueue(WorkItem(WorkKind.NUDGE_EMAIL, application_id, 1))
    await queue.enqueue(WorkItem(WorkKind.NUDGE_EMAIL, application_id, 1))
    await queue.join()
    await queue.stop()
    assert len(sender.messages) == 1


async def test_duplicate_items_before_handling_send_one_email(env: Env) -> None:
    application_id, _ = await _submitted(env)
    env.clock.advance(days=7)
    await env.sweep().run_once()
    await env.sweep().run_once()  # the email is not recorded yet, so it is queued again
    assert len(env.queue.items) == 2

    await env.drain()

    assert len(env.notifier.calls) == 1
    assert (await env.row(application_id)).nudge_email_sent_at is not None


async def test_email_failure_is_retried_on_the_next_tick(env: Env) -> None:
    application_id, _ = await _submitted(env)
    sender = CapturingSender()
    sender.outcome = OutcomeKind.TRANSIENT_FAILURE
    handler = env.handler(notifier=_email_notifier(env, sender, dedup=0))
    env.clock.advance(days=7)

    await env.sweep().run_once()
    await env.drain(handler)

    row = await env.row(application_id)
    assert row.nudge_email_sent_at is None and row.nudge_email_attempts == 1
    assert sender.messages == []

    sender.outcome = OutcomeKind.SENT
    env.clock.advance(minutes=1)
    assert (await env.sweep().run_once()).emails_enqueued == 1
    await env.drain(handler)

    row = await env.row(application_id)
    assert row.nudge_email_sent_at == env.clock.now
    assert len(sender.messages) == 1


async def test_a_failure_inside_the_dedup_window_is_not_counted_again(env: Env) -> None:
    application_id, _ = await _submitted(env)
    sender = CapturingSender()
    sender.outcome = OutcomeKind.TERMINAL_FAILURE
    handler = env.handler(notifier=_email_notifier(env, sender, dedup=600))
    env.clock.advance(days=7)
    for _ in range(4):
        await env.sweep().run_once()
        await env.drain(handler)
    # One real attempt; the engine's dedup answered the other three.
    assert (await env.row(application_id)).nudge_email_attempts == 1


@pytest.mark.parametrize("failure", ["job", "job_missing", "contact", "identity", "notifier"])
async def test_lookup_failures_count_an_attempt_and_do_not_stop_other_rows(
    env: Env, failure: str, caplog: pytest.LogCaptureFixture
) -> None:
    from app.clients.identity import IdentityUnavailableError

    broken, broken_account = await _submitted(env)
    healthy, _ = await _submitted(env)
    env.clock.advance(days=7)
    await env.sweep().run_once()
    assert len(env.queue.items) == 2

    broken_job = (await env.row(broken)).job_id
    if failure == "job_missing":
        del env.jobs.jobs[broken_job]
    elif failure == "contact":
        del env.identity.contacts[broken_account]

    class FlakyJobs:
        async def get_job(self, job_id: uuid.UUID):  # type: ignore[no-untyped-def]
            from app.clients.job import JobUnavailableError

            if failure == "job" and job_id == broken_job:
                raise JobUnavailableError("job-service request failed")
            return await env.jobs.get_job(job_id)

        async def get_jobs(self, ids):  # type: ignore[no-untyped-def]
            return await env.jobs.get_jobs(ids)

    handler = env.handler()
    handler._jobs = FlakyJobs()
    with caplog.at_level(logging.DEBUG):
        for item in env.queue.items:
            if failure == "identity":
                env.identity.contact_error = (
                    IdentityUnavailableError("down") if item.application_id == broken else None
                )
            env.notifier.raises = failure == "notifier" and item.application_id == broken
            await handler.handle(item)

    bad, good = await env.row(broken), await env.row(healthy)
    assert bad.nudge_email_sent_at is None and bad.nudge_email_attempts == 1
    assert good.nudge_email_sent_at is not None and good.nudge_email_attempts == 0
    assert ADDRESS not in caplog.text and "someone@example.com" not in caplog.text


async def test_attempts_cap_stops_retries(env: Env) -> None:
    application_id, _ = await _submitted(env)
    env.notifier.fail = True
    env.clock.advance(days=7)
    sweep = env.sweep(nudge_max_attempts=3)
    handler = env.handler(nudge_max_attempts=3)

    enqueued = []
    for _ in range(6):
        enqueued.append((await sweep.run_once()).emails_enqueued)
        await env.drain(handler)
        env.clock.advance(minutes=1)

    assert enqueued == [1, 1, 1, 0, 0, 0]
    assert len(env.notifier.calls) == 3
    row = await env.row(application_id)
    assert row.nudge_email_attempts == 3 and row.nudge_email_sent_at is None


async def test_fourteen_days_sets_the_flag_once(env: Env) -> None:
    application_id, _ = await _submitted(env)
    env.clock.advance(days=13, hours=23)
    assert (await env.sweep().run_once()).flagged == 0
    assert (await env.row(application_id)).needs_attention is False

    flagged_at = env.clock.advance(hours=1)
    assert (await env.sweep().run_once()).flagged == 1
    env.clock.advance(days=1)
    assert (await env.sweep().run_once()).flagged == 0

    row = await env.row(application_id)
    assert row.needs_attention_since == flagged_at
    assert row.status is S.SUBMITTED
    assert len(await env.timeline(application_id)) == 2  # the flag is not a transition

    page = await env.call(
        lambda s: s.list_admin(admin(), AdminFilters(needs_attention=True), None, 20)
    )
    assert [item.id for item in page.items] == [application_id]


@pytest.mark.parametrize("leave_by", ["self_report", "override", "stale"])
async def test_leaving_submitted_clears_the_flag_and_the_cycle(env: Env, leave_by: str) -> None:
    me = candidate()
    application_id = await env.new_application(me, S.SUBMITTED)
    env.clock.advance(days=14)
    await env.sweep().run_once()
    assert (await env.row(application_id)).needs_attention is True

    if leave_by == "self_report":
        await env.report(me, application_id, S.INTERVIEWING)
    elif leave_by == "override":
        await env.override(admin(), application_id, S.REJECTED)
    else:
        env.clock.advance(days=16)
        await env.sweep().run_once()

    row = await env.row(application_id)
    assert row.needs_attention_since is None and row.cycle_started_at is None


async def test_only_submitted_applications_are_nudged_or_flagged(env: Env) -> None:
    me = candidate()
    interested = await env.new_application(me)
    interviewing = await env.new_application(me, S.SUBMITTED, S.INTERVIEWING)
    offer = await env.new_application(me, S.SUBMITTED, S.INTERVIEWING, S.OFFER)
    env.clock.advance(days=45)

    assert await env.sweep().run_once() == SweepResult()

    assert env.queue.items == []
    for application_id, status in (
        (interested, S.INTERESTED),
        (interviewing, S.INTERVIEWING),
        (offer, S.OFFER),
    ):
        row = await env.row(application_id)
        assert row.status is status
        assert row.needs_attention is False and row.nudge_email_sent_at is None


async def test_a_stale_item_for_an_old_cycle_or_status_does_nothing(env: Env) -> None:
    me = candidate()
    application_id = await env.new_application(me, S.SUBMITTED)
    env.clock.advance(days=7)
    await env.sweep().run_once()
    (item,) = env.queue.items
    await env.report(me, application_id, S.INTERVIEWING)  # the candidate answered first

    await env.drain()

    assert env.notifier.calls == []
    assert (await env.row(application_id)).nudge_email_sent_at is None
    assert item.cycle == 1


async def test_the_sweep_reads_time_only_from_the_injected_clock(env: Env) -> None:
    application_id, _ = await _submitted(env)
    # Real time has not moved; only the injected clock decides.
    env.clock.advance(days=20)
    result = await env.sweep().run_once()
    assert result.flagged == 1 and result.emails_enqueued == 1
    assert (await env.row(application_id)).needs_attention_since == env.clock.now


async def test_batches_are_bounded_and_every_row_is_processed(env: Env) -> None:
    ids = [(await _submitted(env))[0] for _ in range(7)]
    env.clock.advance(days=14)

    result = await env.sweep(batch_size=3).run_once()

    assert result.flagged == 7 and result.emails_enqueued == 7
    assert {item.application_id for item in env.queue.items} == set(ids)
