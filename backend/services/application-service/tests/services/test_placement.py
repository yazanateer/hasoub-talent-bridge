"""Hired and Placed (Requirement 10)."""

from datetime import timedelta

import pytest

from app.clients.candidate import AlreadyPlaced, Conflict, NoRecord, Placed, Unavailable
from app.models.enums import ApplicationStatus, PlacementStatus
from app.worker.queue import WorkItem, WorkKind
from tests.conftest import Env, requires_db
from tests.fakes import admin, candidate

pytestmark = [pytest.mark.integration, requires_db]

S = ApplicationStatus
P = PlacementStatus
TO_OFFER = (S.SUBMITTED, S.INTERVIEWING, S.OFFER)


async def test_self_reported_hired_requests_the_placement(env: Env) -> None:
    me = candidate()
    application_id = await env.new_application(me, *TO_OFFER)
    assert (await env.row(application_id)).placement_status is None

    await env.report(me, application_id, S.HIRED)

    assert (await env.row(application_id)).placement_status is P.PENDING
    assert env.queue.items == [WorkItem(WorkKind.PLACEMENT, application_id, 0)]

    await env.drain()

    (request,) = env.candidates.placement_calls
    assert request.account_identifier == me.account_id
    assert request.application_id == application_id
    assert request.actor_id == str(me.account_id) and request.actor_kind == "Candidate"
    assert request.idempotency_key == f"placement:{application_id}"
    row = await env.row(application_id)
    assert row.placement_status is P.SUCCEEDED and row.status is S.HIRED
    assert row.placement_attempts == 1


async def test_override_to_hired_requests_the_placement_with_the_admin_as_actor(env: Env) -> None:
    me, hl = candidate(), admin()
    application_id = await env.new_application(me)

    detail = await env.override(hl, application_id, S.HIRED)
    assert detail.placement_status is P.PENDING
    await env.drain()

    (request,) = env.candidates.placement_calls
    assert request.account_identifier == me.account_id
    assert request.actor_id == str(hl.account_id) and request.actor_kind == "HL_Admin"
    detail = await env.call(lambda s: s.get_admin(hl, application_id))
    assert detail.placement_status is P.SUCCEEDED


async def test_already_placed_counts_as_success(env: Env) -> None:
    env.candidates.placement_outcome = AlreadyPlaced()
    me = candidate()
    application_id = await env.new_application(me, *TO_OFFER, S.HIRED)
    await env.drain()
    assert (await env.row(application_id)).placement_status is P.SUCCEEDED


async def test_conflict_is_recorded_for_the_admin_and_never_retried(env: Env) -> None:
    env.candidates.placement_outcome = Conflict(current_state="Declined")
    me, hl = candidate(), admin()
    application_id = await env.new_application(me, *TO_OFFER, S.HIRED)
    await env.drain()

    row = await env.row(application_id)
    assert row.placement_status is P.CONFLICT and row.status is S.HIRED
    detail = await env.call(lambda s: s.get_admin(hl, application_id))
    assert detail.placement_status is P.CONFLICT

    for _ in range(3):
        env.clock.advance(hours=1)
        assert (await env.sweep().run_once()).placements_enqueued == 0
    await env.handler().handle(WorkItem(WorkKind.PLACEMENT, application_id))  # a stray item
    assert len(env.candidates.placement_calls) == 1


@pytest.mark.parametrize("outage", [Unavailable(), NoRecord()])
async def test_outage_keeps_hired_and_retries_after_the_retry_interval(env: Env, outage) -> None:  # type: ignore[no-untyped-def]
    env.candidates.placement_outcome = outage
    me = candidate()
    application_id = await env.new_application(me, *TO_OFFER, S.HIRED)
    await env.drain()

    row = await env.row(application_id)
    assert row.status is S.HIRED  # never rolled back
    assert row.placement_status is P.PENDING
    assert row.placement_attempts == 1 and row.placement_last_attempt_at == env.clock.now
    assert len(await env.timeline(application_id)) == 5

    sweep = env.sweep(placement_retry=timedelta(seconds=300))
    env.clock.advance(seconds=299)
    assert (await sweep.run_once()).placements_enqueued == 0  # too soon
    env.clock.advance(seconds=1)
    assert (await sweep.run_once()).placements_enqueued == 1
    await env.drain()
    assert (await env.row(application_id)).placement_attempts == 2
    assert (await env.row(application_id)).placement_status is P.PENDING

    # candidate-service is back: the retry succeeds with the same idempotency key.
    env.candidates.placement_outcome = Placed()
    env.clock.advance(seconds=300)
    assert (await sweep.run_once()).placements_enqueued == 1
    await env.drain()
    row = await env.row(application_id)
    assert row.placement_status is P.SUCCEEDED and row.status is S.HIRED
    assert {c.idempotency_key for c in env.candidates.placement_calls} == {
        f"placement:{application_id}"
    }
    env.clock.advance(hours=1)
    assert (await sweep.run_once()).placements_enqueued == 0


async def test_a_lost_queue_item_is_healed_by_the_sweep(env: Env) -> None:
    application_id = await env.new_application(candidate(), *TO_OFFER, S.HIRED)
    env.queue.items.clear()  # the best-effort enqueue was lost

    assert (await env.sweep().run_once()).placements_enqueued == 1
    await env.drain()
    assert (await env.row(application_id)).placement_status is P.SUCCEEDED


async def test_a_failing_enqueue_does_not_fail_the_hired_change(env: Env) -> None:
    me = candidate()
    application_id = await env.new_application(me, *TO_OFFER)

    async def broken(_: WorkItem) -> None:
        raise RuntimeError("queue down")

    env.queue.enqueue = broken  # type: ignore[method-assign,assignment]
    result = await env.report(me, application_id, S.HIRED)
    assert result.status is S.HIRED
    assert (await env.row(application_id)).placement_status is P.PENDING


async def test_the_request_is_safe_to_repeat(env: Env) -> None:
    application_id = await env.new_application(candidate(), *TO_OFFER, S.HIRED)
    item = WorkItem(WorkKind.PLACEMENT, application_id)
    handler = env.handler()
    for _ in range(3):
        await handler.handle(item)
    assert len(env.candidates.placement_calls) == 1  # resolved after the first
    assert (await env.row(application_id)).placement_status is P.SUCCEEDED


async def test_other_applications_of_the_candidate_are_untouched(env: Env) -> None:
    me = candidate()
    other_submitted = await env.new_application(me, S.SUBMITTED)
    other_interested = await env.new_application(me)
    before = {i: await env.row(i) for i in (other_submitted, other_interested)}
    hired = await env.new_application(me, *TO_OFFER, S.HIRED)
    await env.drain()

    assert (await env.row(hired)).placement_status is P.SUCCEEDED
    for application_id, old in before.items():
        row = await env.row(application_id)
        assert row.status is old.status and row.status_changed_at == old.status_changed_at
        assert row.placement_status is None
        assert len(await env.timeline(application_id)) == (2 if old.status is S.SUBMITTED else 1)


async def test_rehiring_after_a_resolved_placement_asks_nothing_again(env: Env) -> None:
    hl = admin()
    application_id = await env.new_application(candidate(), *TO_OFFER, S.HIRED)
    await env.drain()
    await env.override(hl, application_id, S.OFFER)
    await env.override(hl, application_id, S.HIRED)
    await env.drain()
    assert len(env.candidates.placement_calls) == 1
    assert (await env.row(application_id)).placement_status is P.SUCCEEDED


async def test_a_placement_item_for_an_unknown_application_is_ignored(env: Env) -> None:
    import uuid

    await env.handler().handle(WorkItem(WorkKind.PLACEMENT, uuid.uuid4()))
    assert env.candidates.placement_calls == []
