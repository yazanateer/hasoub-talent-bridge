"""Application timeline and audit (Requirement 6)."""

import uuid

import pytest

from app.models.application_timeline import ApplicationTimelineEntry, TimelineEntryImmutable
from app.models.enums import SYSTEM_ACTOR_ID, ActorKind, ApplicationStatus
from app.services.errors import NotFound, TransitionNotPermitted
from tests.conftest import Env, requires_db
from tests.fakes import admin, candidate

pytestmark = [pytest.mark.integration, requires_db]

S = ApplicationStatus


async def test_one_entry_per_transition_with_actor_kind_and_clock_time(env: Env) -> None:
    me, hl = candidate(), admin()
    application_id = await env.new_application(me)
    created = env.clock.now
    submitted = env.clock.advance(days=1)
    await env.report(me, application_id, S.SUBMITTED)
    staled = env.clock.advance(days=30)
    await env.sweep().run_once()
    overridden = env.clock.advance(days=1)
    await env.override(hl, application_id, S.OFFER)

    entries = await env.timeline(application_id)

    assert [
        (e.from_status, e.to_status, e.actor_id, e.actor_kind, e.is_override, e.created_at)
        for e in entries
    ] == [
        (None, S.INTERESTED, str(me.account_id), ActorKind.CANDIDATE, False, created),
        (S.INTERESTED, S.SUBMITTED, str(me.account_id), ActorKind.CANDIDATE, False, submitted),
        (S.SUBMITTED, S.STALE, SYSTEM_ACTOR_ID, ActorKind.SYSTEM, False, staled),
        (S.STALE, S.OFFER, str(hl.account_id), ActorKind.HL_ADMIN, True, overridden),
    ]


async def test_entries_cannot_be_updated_or_deleted_through_the_orm(env: Env) -> None:
    application_id = await env.new_application(candidate(), S.SUBMITTED)
    async with env.sessionmaker() as db:
        entry = await db.get(ApplicationTimelineEntry, (await env.timeline(application_id))[0].id)
        assert entry is not None
        entry.actor_id = "someone-else"
        with pytest.raises(TimelineEntryImmutable):
            await db.commit()
        await db.rollback()
        await db.delete(entry)
        with pytest.raises(TimelineEntryImmutable):
            await db.commit()
    assert len(await env.timeline(application_id)) == 2


def test_no_service_code_updates_or_deletes_timeline_entries() -> None:
    """No update or delete statement targets the timeline anywhere in the app."""
    from pathlib import Path

    for path in (Path(__file__).parents[2] / "app").rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        assert "update(ApplicationTimelineEntry" not in source, path
        assert "delete(ApplicationTimelineEntry" not in source, path


async def test_admin_timeline_is_ascending_with_a_stable_tie_break(env: Env) -> None:
    me, hl = candidate(), admin()
    application_id = await env.new_application(me)
    # Several transitions at the very same instant: order must be append order.
    for status in (S.SUBMITTED, S.INTERVIEWING, S.OFFER, S.HIRED):
        await env.override(hl, application_id, status)

    detail = await env.call(lambda s: s.get_admin(hl, application_id))

    assert [t.to_status for t in detail.timeline] == [
        S.INTERESTED,
        S.SUBMITTED,
        S.INTERVIEWING,
        S.OFFER,
        S.HIRED,
    ]
    assert len({t.created_at for t in detail.timeline}) == 1
    assert detail.timeline[0].actor_id == str(me.account_id)
    assert detail.timeline[0].is_override is False and detail.timeline[1].is_override is True


async def test_candidate_history_hides_the_admin_and_the_override_marker(env: Env) -> None:
    me, hl = candidate(), admin()
    application_id = await env.new_application(me, S.SUBMITTED)
    await env.override(hl, application_id, S.INTERVIEWING)

    history = await env.call(lambda s: s.own_history(me, application_id))

    assert [(h.from_status, h.to_status, h.actor_kind) for h in history] == [
        (None, S.INTERESTED, ActorKind.CANDIDATE),
        (S.INTERESTED, S.SUBMITTED, ActorKind.CANDIDATE),
        (S.SUBMITTED, S.INTERVIEWING, ActorKind.HL_ADMIN),
    ]
    dumped = "".join(h.model_dump_json() for h in history)
    assert str(hl.account_id) not in dumped
    assert "actor_id" not in dumped and "is_override" not in dumped


async def test_another_candidates_history_is_not_found(env: Env) -> None:
    application_id = await env.new_application(candidate())
    with pytest.raises(NotFound):
        await env.call(lambda s: s.own_history(candidate(), application_id))
    with pytest.raises(NotFound):
        await env.call(lambda s: s.own_history(candidate(), uuid.uuid4()))


async def test_a_failed_transition_writes_nothing(env: Env) -> None:
    me = candidate()
    application_id = await env.new_application(me)
    with pytest.raises(TransitionNotPermitted):
        await env.report(me, application_id, S.HIRED)
    assert len(await env.timeline(application_id)) == 1


def test_timeline_columns_hold_ids_and_statuses_only() -> None:
    assert {c.name for c in ApplicationTimelineEntry.__table__.columns} == {
        "id",
        "application_id",
        "from_status",
        "to_status",
        "actor_id",
        "actor_kind",
        "is_override",
        "created_at",
    }
