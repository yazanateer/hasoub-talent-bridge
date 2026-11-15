"""Stale and reactivation (Requirement 9)."""

import pytest

from app.models.enums import SYSTEM_ACTOR_ID, ActorKind, ApplicationStatus
from app.services.applications import AdminFilters
from app.services.errors import TransitionNotPermitted
from app.services.sweep import SweepResult
from tests.conftest import Env, requires_db
from tests.fakes import admin, candidate

pytestmark = [pytest.mark.integration, requires_db]

S = ApplicationStatus


async def _stale(env: Env, me):  # type: ignore[no-untyped-def]
    application_id = await env.new_application(me, S.SUBMITTED)
    env.clock.advance(days=30)
    assert (await env.sweep().run_once()).staled == 1
    return application_id


async def test_twenty_nine_days_changes_nothing_thirty_goes_stale(env: Env) -> None:
    application_id = await env.new_application(candidate(), S.SUBMITTED)
    env.clock.advance(days=29, hours=23)
    assert (await env.sweep().run_once()).staled == 0
    assert (await env.row(application_id)).status is S.SUBMITTED

    staled_at = env.clock.advance(hours=1)
    assert (await env.sweep().run_once()).staled == 1

    row = await env.row(application_id)
    assert row.status is S.STALE and row.status_changed_at == staled_at
    entries = await env.timeline(application_id)
    assert len(entries) == 3
    last = entries[-1]
    assert (last.from_status, last.to_status) == (S.SUBMITTED, S.STALE)
    assert last.actor_id == SYSTEM_ACTOR_ID and last.actor_kind is ActorKind.SYSTEM
    assert last.is_override is False and last.created_at == staled_at

    # Already moved: a later sweep leaves it alone and appends nothing.
    env.clock.advance(days=40)
    assert await env.sweep().run_once() == SweepResult()
    assert len(await env.timeline(application_id)) == 3


async def test_stale_is_out_of_active_count_but_visible(env: Env) -> None:
    me, hl = candidate(), admin()
    application_id = await _stale(env, me)
    page = await env.call(lambda s: s.list_admin(hl, AdminFilters(), None, 20))
    assert page.active_count == 0
    assert [i.id for i in page.items] == [application_id]
    own = await env.call(lambda s: s.list_own(me, None, 20))
    assert [(i.id, i.status) for i in own.items] == [(application_id, S.STALE)]


@pytest.mark.parametrize("target", [S.SUBMITTED, S.INTERVIEWING, S.OFFER, S.REJECTED, S.WITHDRAWN])
async def test_reactivate_to_each_allowed_target_in_one_step(
    env: Env, target: ApplicationStatus
) -> None:
    me = candidate()
    application_id = await _stale(env, me)
    marker = (await env.row(application_id)).submission_marker_at
    reactivated_at = env.clock.advance(days=3)

    result = await env.report(me, application_id, target)  # no confirmation step

    assert result.status is target
    row = await env.row(application_id)
    assert row.submission_marker_at == marker  # so Referral_Count is unchanged
    if target is S.SUBMITTED:
        assert row.cycle_started_at == reactivated_at and row.nudge_cycle == 2
        assert row.nudge_email_sent_at is None and row.nudge_email_attempts == 0
    else:
        assert row.cycle_started_at is None and row.nudge_cycle == 1
    last = (await env.timeline(application_id))[-1]
    assert (last.from_status, last.to_status, last.actor_kind) == (
        S.STALE,
        target,
        ActorKind.CANDIDATE,
    )


@pytest.mark.parametrize("target", [S.INTERESTED, S.HIRED, S.DECLINED_BY_CANDIDATE])
async def test_disallowed_targets_from_stale_are_rejected(
    env: Env, target: ApplicationStatus
) -> None:
    me = candidate()
    application_id = await _stale(env, me)
    with pytest.raises(TransitionNotPermitted) as exc_info:
        await env.report(me, application_id, target)
    assert exc_info.value.current_status == "Stale"
    assert (await env.row(application_id)).status is S.STALE


async def test_reactivating_to_submitted_starts_a_new_cycle_with_a_new_email(env: Env) -> None:
    me = candidate()
    application_id = await env.new_application(me, S.SUBMITTED)
    from app.clients.identity import Recipient

    env.identity.contacts[me.account_id] = Recipient(email="c@example.com", locale="he")
    env.clock.advance(days=7)
    await env.sweep().run_once()
    await env.drain()
    assert [c["cycle"] for c in env.notifier.calls] == [1]
    env.clock.advance(days=23)
    await env.sweep().run_once()
    assert (await env.row(application_id)).status is S.STALE

    await env.report(me, application_id, S.SUBMITTED)

    env.clock.advance(days=6, hours=23)
    assert await env.sweep().run_once() == SweepResult()
    env.clock.advance(hours=1)
    assert (await env.sweep().run_once()).emails_enqueued == 1
    await env.drain()
    assert [c["cycle"] for c in env.notifier.calls] == [1, 2]
    env.clock.advance(days=7)
    assert (await env.sweep().run_once()).flagged == 1
    env.clock.advance(days=16)
    assert (await env.sweep().run_once()).staled == 1
    assert [e.to_status for e in await env.timeline(application_id)] == [
        S.INTERESTED,
        S.SUBMITTED,
        S.STALE,
        S.SUBMITTED,
        S.STALE,
    ]


@pytest.mark.parametrize("target", [S.INTERVIEWING, S.OFFER])
async def test_reactivating_to_interviewing_or_offer_starts_no_cycle(
    env: Env, target: ApplicationStatus
) -> None:
    me = candidate()
    application_id = await _stale(env, me)
    await env.report(me, application_id, target)
    env.clock.advance(days=60)

    assert await env.sweep().run_once() == SweepResult()
    assert env.queue.items == []
    assert (await env.row(application_id)).status is target


async def test_a_row_moved_out_of_submitted_before_the_sweep_is_not_staled(env: Env) -> None:
    me = candidate()
    application_id = await env.new_application(me, S.SUBMITTED)
    env.clock.advance(days=30)
    await env.report(me, application_id, S.INTERVIEWING)

    assert (await env.sweep().run_once()).staled == 0
    assert (await env.row(application_id)).status is S.INTERVIEWING
    assert len(await env.timeline(application_id)) == 3


async def test_stale_rows_and_their_timeline_are_kept(env: Env) -> None:
    application_id = await _stale(env, candidate())
    env.clock.advance(days=400)
    await env.sweep().run_once()
    assert (await env.row(application_id)).status is S.STALE
    assert len(await env.timeline(application_id)) == 3
