"""HL_Admin override (Requirement 5)."""

import itertools
import uuid

import pytest

from app.models.enums import ActorKind, ApplicationStatus, PlacementStatus
from app.services.errors import Forbidden, NotFound, ValidationFailed
from tests.conftest import Env, requires_db
from tests.fakes import admin, candidate, referrer

pytestmark = [pytest.mark.integration, requires_db]

S = ApplicationStatus


async def _stale_application(env: Env, me) -> uuid.UUID:  # type: ignore[no-untyped-def]
    application_id = await env.new_application(me, S.SUBMITTED)
    env.clock.advance(days=30)
    await env.sweep().run_once()
    assert (await env.row(application_id)).status is S.STALE
    return application_id


@pytest.mark.parametrize(
    ("frm", "to"),
    [(f, t) for f, t in itertools.product(S, S) if f is not t and t is not S.STALE],
)
async def test_admin_sets_any_status_from_any_status(
    env: Env, frm: ApplicationStatus, to: ApplicationStatus
) -> None:
    me, hl = candidate(), admin()
    if frm is S.STALE:
        application_id = await _stale_application(env, me)
    else:
        application_id = await env.new_application(me)
        if frm is not S.INTERESTED:
            await env.override(hl, application_id, frm)
    entries_before = len(await env.timeline(application_id))
    env.clock.advance(hours=1)

    detail = await env.override(hl, application_id, to)

    assert detail.status is to
    row = await env.row(application_id)
    assert row.status is to and row.status_changed_at == env.clock.now
    entries = await env.timeline(application_id)
    assert len(entries) == entries_before + 1
    last = entries[-1]
    assert (last.from_status, last.to_status) == (frm, to)
    assert last.actor_id == str(hl.account_id)
    assert last.actor_kind is ActorKind.HL_ADMIN
    assert last.is_override is True
    assert last.created_at == env.clock.now
    assert detail.timeline[-1].is_override is True
    assert detail.timeline[-1].actor_id == str(hl.account_id)


async def test_override_to_the_current_status_is_a_no_op(env: Env) -> None:
    application_id = await env.new_application(candidate(), S.SUBMITTED)
    before = await env.row(application_id)
    env.clock.advance(hours=1)

    detail = await env.override(admin(), application_id, S.SUBMITTED)

    assert detail.status is S.SUBMITTED
    assert (await env.row(application_id)).status_changed_at == before.status_changed_at
    assert len(await env.timeline(application_id)) == 2


async def test_override_to_stale_is_a_validation_error(env: Env) -> None:
    application_id = await env.new_application(candidate(), S.SUBMITTED)
    with pytest.raises(ValidationFailed):
        await env.override(admin(), application_id, S.STALE)
    assert (await env.row(application_id)).status is S.SUBMITTED
    assert len(await env.timeline(application_id)) == 2


async def test_unknown_application_is_not_found(env: Env) -> None:
    with pytest.raises(NotFound):
        await env.override(admin(), uuid.uuid4(), S.HIRED)


async def test_a_non_admin_cannot_override(env: Env) -> None:
    me = candidate()
    application_id = await env.new_application(me)
    for session in (me, referrer(), candidate()):
        with pytest.raises(Forbidden):
            await env.override(session, application_id, S.HIRED)
    assert (await env.row(application_id)).status is S.INTERESTED
    assert len(await env.timeline(application_id)) == 1


async def test_override_out_of_hired_never_calls_candidate_service(env: Env) -> None:
    hl = admin()
    application_id = await env.new_application(candidate(), S.SUBMITTED)
    await env.override(hl, application_id, S.HIRED)
    await env.drain()
    assert (await env.row(application_id)).placement_status is PlacementStatus.SUCCEEDED
    calls = len(env.candidates.placement_calls)
    env.queue.items.clear()

    await env.override(hl, application_id, S.REJECTED)

    assert len(env.candidates.placement_calls) == calls  # the Placed state is not reversed
    assert env.queue.items == []
    row = await env.row(application_id)
    assert row.status is S.REJECTED and row.placement_status is PlacementStatus.SUCCEEDED


async def test_admin_jump_sets_the_submission_marker(env: Env) -> None:
    application_id = await env.new_application(candidate())
    await env.override(admin(), application_id, S.INTERVIEWING)
    row = await env.row(application_id)
    assert row.submission_marker_at == env.clock.now
    assert row.cycle_started_at is None  # only Submitted starts a Nudge_Cycle


async def test_override_to_submitted_starts_a_cycle_and_leaving_clears_the_flag(env: Env) -> None:
    hl = admin()
    application_id = await env.new_application(candidate(), S.SUBMITTED)
    env.clock.advance(days=14)
    await env.sweep().run_once()
    assert (await env.row(application_id)).needs_attention is True

    await env.override(hl, application_id, S.INTERVIEWING)
    assert (await env.row(application_id)).needs_attention is False

    await env.override(hl, application_id, S.SUBMITTED)
    row = await env.row(application_id)
    assert row.nudge_cycle == 2 and row.cycle_started_at == env.clock.now
    assert row.needs_attention is False
