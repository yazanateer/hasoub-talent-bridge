"""Catch-up after downtime, and repeated or concurrent sweeps (8.6, 8.7, 9.1, NFR 1.1)."""

import asyncio

import pytest

from app.clients.identity import Recipient
from app.models.enums import ActorKind, ApplicationStatus
from app.services.sweep import SweepResult
from tests.conftest import Env, requires_db
from tests.fakes import candidate

pytestmark = [pytest.mark.integration, requires_db]

S = ApplicationStatus


async def _submitted(env: Env):  # type: ignore[no-untyped-def]
    me = candidate()
    env.identity.contacts[me.account_id] = Recipient(email="c@example.com", locale="en")
    return await env.new_application(me, S.SUBMITTED)


async def test_ten_days_of_downtime_then_one_run_sends_the_seven_day_email(env: Env) -> None:
    application_id = await _submitted(env)
    env.clock.advance(days=10)  # the sweep never ran in between

    result = await env.sweep().run_once()
    await env.drain()

    assert result == SweepResult(emails_enqueued=1)
    assert len(env.notifier.calls) == 1
    row = await env.row(application_id)
    assert row.nudge_email_sent_at is not None and row.needs_attention is False


async def test_twenty_days_of_downtime_applies_both_elapsed_thresholds_once(env: Env) -> None:
    application_id = await _submitted(env)
    env.clock.advance(days=20)

    result = await env.sweep().run_once()
    await env.drain()

    assert result == SweepResult(flagged=1, emails_enqueued=1)
    row = await env.row(application_id)
    assert row.needs_attention is True and row.nudge_email_sent_at is not None
    assert row.status is S.SUBMITTED


async def test_a_31_day_old_row_goes_stale_with_no_email_and_no_flag(env: Env) -> None:
    application_id = await _submitted(env)
    env.clock.advance(days=31)

    result = await env.sweep().run_once()
    await env.drain()

    assert result == SweepResult(staled=1)
    assert env.notifier.calls == [] and env.queue.items == []
    row = await env.row(application_id)
    assert row.status is S.STALE
    assert row.needs_attention is False and row.nudge_email_sent_at is None
    assert row.cycle_started_at is None
    last = (await env.timeline(application_id))[-1]
    assert (last.from_status, last.to_status, last.actor_kind) == (
        S.SUBMITTED,
        S.STALE,
        ActorKind.SYSTEM,
    )


async def test_mixed_ages_in_one_run(env: Env) -> None:
    young = await _submitted(env)
    env.clock.advance(days=3)
    week = await _submitted(env)
    env.clock.advance(days=12)
    fortnight = await _submitted(env)
    env.clock.advance(days=16)
    # ages now: young 31d, week 28d, fortnight 16d
    result = await env.sweep().run_once()

    assert result == SweepResult(staled=1, flagged=2, emails_enqueued=2)
    assert (await env.row(young)).status is S.STALE
    assert (await env.row(week)).needs_attention and (await env.row(fortnight)).needs_attention
    assert {i.application_id for i in env.queue.items} == {week, fortnight}


async def test_running_twice_produces_one_effect(env: Env) -> None:
    stale = await _submitted(env)
    env.clock.advance(days=16)
    flagged = await _submitted(env)
    env.clock.advance(days=15)  # 31 days and 15 days

    first = await env.sweep().run_once()
    await env.drain()
    second = await env.sweep().run_once()
    await env.drain()

    assert first == SweepResult(staled=1, flagged=1, emails_enqueued=1)
    assert second == SweepResult()
    assert len(env.notifier.calls) == 1
    assert len(await env.timeline(stale)) == 3
    assert len(await env.timeline(flagged)) == 2


async def test_concurrent_sweeps_produce_one_effect(env: Env) -> None:
    stale_ids = [await _submitted(env) for _ in range(12)]
    env.clock.advance(days=16)
    flag_ids = [await _submitted(env) for _ in range(12)]
    env.clock.advance(days=15)

    results = await asyncio.gather(
        *(env.sweep(batch_size=5).run_once() for _ in range(4))  # four "replicas"
    )
    await env.drain()

    assert sum(r.staled for r in results) == 12
    assert sum(r.flagged for r in results) == 12
    for application_id in stale_ids:
        entries = await env.timeline(application_id)
        assert [e.to_status for e in entries] == [S.INTERESTED, S.SUBMITTED, S.STALE]
    for application_id in flag_ids:
        row = await env.row(application_id)
        assert row.needs_attention is True and row.nudge_email_sent_at is not None
    # Each flagged row may have been queued by several sweeps, yet got one email.
    assert len(env.notifier.calls) == 12
    assert {c["application_id"] for c in env.notifier.calls} == set(flag_ids)


async def test_one_failing_row_does_not_stop_the_run(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import applications

    ids = [await _submitted(env) for _ in range(4)]
    env.clock.advance(days=30)
    real = applications.apply_transition
    target = "app.services.sweep.apply_transition"

    def flaky(db, app, *args, **kwargs):  # type: ignore[no-untyped-def]
        if app.id == ids[1]:
            raise RuntimeError("boom")
        return real(db, app, *args, **kwargs)

    monkeypatch.setattr(target, flaky)

    result = await env.sweep(batch_size=2).run_once()

    assert result.staled == 3
    statuses = {i: (await env.row(i)).status for i in ids}
    assert statuses[ids[1]] is S.SUBMITTED
    assert all(status is S.STALE for i, status in statuses.items() if i != ids[1])

    # Healed on the next run, without manual repair (NFR 1.2).
    monkeypatch.setattr(target, real)
    assert (await env.sweep().run_once()).staled == 1
    assert (await env.row(ids[1])).status is S.STALE
