"""Candidate and HL_Admin views (Requirement 7, 9.4, 9.5, 12.5)."""

import uuid

import pytest

from app.models.enums import ApplicationStatus
from app.schemas.admin import ApplicationAdminListItem
from app.schemas.candidate import ApplicationCandidateRead
from app.schemas.common import Page
from app.services.applications import AdminFilters
from app.services.errors import Forbidden, NotFound, ValidationFailed
from app.services.session import Session
from tests.conftest import Env, requires_db
from tests.fakes import admin, candidate, referrer

pytestmark = [pytest.mark.integration, requires_db]

S = ApplicationStatus


async def _list_own(
    env: Env, session: Session, cursor: str | None, limit: int
) -> Page[ApplicationCandidateRead]:
    return await env.call(lambda s: s.list_own(session, cursor, limit))


async def _get_own(env: Env, session: Session, application_id: uuid.UUID) -> object:
    return await env.call(lambda s: s.get_own(session, application_id))


async def _own_history(env: Env, session: Session, application_id: uuid.UUID) -> object:
    return await env.call(lambda s: s.own_history(session, application_id))


async def _list_admin(env: Env, session: Session) -> object:
    return await env.call(lambda s: s.list_admin(session, AdminFilters(), None, 20))


async def _get_admin(env: Env, session: Session, application_id: uuid.UUID) -> object:
    return await env.call(lambda s: s.get_admin(session, application_id))


async def test_candidate_list_shows_only_own_rows_newest_change_first(env: Env) -> None:
    me, other = candidate(), candidate()
    first = await env.new_application(me)
    env.clock.advance(minutes=1)
    second = await env.new_application(me, S.SUBMITTED)
    env.clock.advance(minutes=1)
    await env.new_application(other, S.SUBMITTED)
    env.clock.advance(minutes=1)
    await env.report(me, first, S.WITHDRAWN)  # now the most recently changed

    page = await env.call(lambda s: s.list_own(me, None, 20))

    assert [item.id for item in page.items] == [first, second]
    assert [item.status for item in page.items] == [S.WITHDRAWN, S.SUBMITTED]
    assert page.next_cursor is None
    assert all(isinstance(item, ApplicationCandidateRead) for item in page.items)
    assert page.items[0].job is not None and page.items[0].job.company_name == "Acme"


async def test_one_batched_job_request_per_page(env: Env) -> None:
    me = candidate()
    for _ in range(5):
        await env.new_application(me)
    env.jobs.batch_calls.clear()
    env.jobs.get_job_calls.clear()

    await env.call(lambda s: s.list_own(me, None, 20))
    assert len(env.jobs.batch_calls) == 1 and len(env.jobs.batch_calls[0]) == 5
    assert env.jobs.get_job_calls == []

    env.candidates.lookup_calls.clear()
    await env.call(lambda s: s.list_admin(admin(), AdminFilters(), None, 20))
    assert len(env.jobs.batch_calls) == 2
    assert len(env.candidates.lookup_calls) == 1


async def test_candidate_paging_is_stable_with_identical_timestamps(env: Env) -> None:
    me = candidate()
    ids = {await env.new_application(me) for _ in range(5)}  # same clock instant

    seen: list[uuid.UUID] = []
    cursor = None
    for _ in range(3):
        page = await _list_own(env, me, cursor, 2)
        seen += [item.id for item in page.items]
        cursor = page.next_cursor
        if cursor is None:
            break
    assert len(seen) == 5 and set(seen) == ids
    assert seen == sorted(seen, reverse=True)  # tie-break by id, descending


async def test_get_own_and_by_job(env: Env) -> None:
    me = candidate()
    job = env.jobs.add()
    application_id = await env.new_application(me, job_id=job.id)

    assert (await env.call(lambda s: s.get_own(me, application_id))).id == application_id
    by_job = await env.call(lambda s: s.get_own_for_job(me, job.id))
    assert by_job.id == application_id and by_job.job is not None
    assert by_job.job.application_link == job.application_link

    with pytest.raises(NotFound):
        await env.call(lambda s: s.get_own_for_job(me, env.jobs.add().id))
    stranger = candidate()
    with pytest.raises(NotFound):
        await env.call(lambda s: s.get_own(stranger, application_id))
    with pytest.raises(NotFound):
        await env.call(lambda s: s.get_own_for_job(stranger, job.id))


async def test_admin_filters_and_active_count(env: Env) -> None:
    hl = admin()
    a, b = candidate(), candidate()
    job = env.jobs.add()
    interested = await env.new_application(a, job_id=job.id)
    submitted = await env.new_application(b, S.SUBMITTED, job_id=job.id)
    interviewing = await env.new_application(a, S.SUBMITTED, S.INTERVIEWING)
    rejected = await env.new_application(a, S.SUBMITTED, S.REJECTED)
    old = await env.new_application(b, S.SUBMITTED)
    env.clock.advance(days=14)
    await env.report(b, submitted, S.SUBMITTED)  # no-op: still the old cycle
    await env.sweep().run_once()  # flags `submitted` and `old`
    env.clock.advance(days=16)
    await env.sweep().run_once()  # both pass 30 days: Stale
    fresh = await env.new_application(b, S.SUBMITTED)

    async def listing(**filters: object) -> tuple[set[uuid.UUID], int]:
        page = await env.call(lambda s: s.list_admin(hl, AdminFilters(**filters), None, 100))  # type: ignore[arg-type]
        return {item.id for item in page.items}, page.active_count

    everything, active = await listing()
    assert everything == {interested, submitted, interviewing, rejected, old, fresh}
    assert active == 3  # Interested, Interviewing, fresh Submitted; Stale and Rejected excluded

    assert await listing(status=S.STALE) == ({submitted, old}, 0)
    assert await listing(status=S.SUBMITTED) == ({fresh}, 1)
    assert await listing(job_id=job.id) == ({interested, submitted}, 1)
    assert await listing(candidate_account_id=a.account_id) == (
        {interested, interviewing, rejected},
        2,
    )
    assert await listing(needs_attention=True) == (set(), 0)  # leaving Submitted cleared it
    assert (await listing(needs_attention=False))[0] == everything
    assert await listing(candidate_account_id=b.account_id, status=S.STALE, job_id=job.id) == (
        {submitted},
        0,
    )


async def test_admin_needs_attention_filter_shows_flagged_rows(env: Env) -> None:
    hl = admin()
    flagged = await env.new_application(candidate(), S.SUBMITTED)
    env.clock.advance(days=14)
    await env.sweep().run_once()
    quiet = await env.new_application(candidate(), S.SUBMITTED)

    page = await env.call(lambda s: s.list_admin(hl, AdminFilters(needs_attention=True), None, 20))
    assert [item.id for item in page.items] == [flagged]
    assert page.items[0].needs_attention is True
    page = await env.call(lambda s: s.list_admin(hl, AdminFilters(needs_attention=False), None, 20))
    assert [item.id for item in page.items] == [quiet]


async def test_admin_paging_default_and_bounds(env: Env) -> None:
    hl = admin()
    me = candidate()
    for _ in range(7):
        env.clock.advance(seconds=1)
        await env.new_application(me)

    first = await env.call(lambda s: s.list_admin(hl, AdminFilters(), None, 3))
    assert len(first.items) == 3 and first.next_cursor is not None
    assert first.active_count == 7  # the count covers the filter, not the page
    second = await env.call(lambda s: s.list_admin(hl, AdminFilters(), first.next_cursor, 3))
    third = await env.call(lambda s: s.list_admin(hl, AdminFilters(), second.next_cursor, 3))
    assert third.next_cursor is None and len(third.items) == 1
    ids = [i.id for i in first.items + second.items + third.items]
    assert len(set(ids)) == 7
    changed = [i.status_changed_at for i in first.items + second.items + third.items]
    assert changed == sorted(changed, reverse=True)

    with pytest.raises(ValidationFailed):
        await env.call(lambda s: s.list_admin(hl, AdminFilters(), "not-a-cursor", 3))
    # The service clamps an out-of-range limit to at most 100.
    assert (
        len((await env.call(lambda s: s.list_admin(hl, AdminFilters(), None, 10_000))).items) == 7
    )


async def test_stale_stays_visible_to_admin_and_candidate_but_not_in_active_count(
    env: Env,
) -> None:
    me, hl = candidate(), admin()
    application_id = await env.new_application(me, S.SUBMITTED)
    env.clock.advance(days=30)
    await env.sweep().run_once()

    page = await env.call(lambda s: s.list_admin(hl, AdminFilters(), None, 20))
    assert [(i.id, i.status) for i in page.items] == [(application_id, S.STALE)]
    assert page.active_count == 0
    assert (await env.call(lambda s: s.get_admin(hl, application_id))).status is S.STALE
    own = await env.call(lambda s: s.list_own(me, None, 20))
    assert [(i.id, i.status) for i in own.items] == [(application_id, S.STALE)]
    assert own.items[0].allowed_statuses == [
        S.SUBMITTED,
        S.INTERVIEWING,
        S.OFFER,
        S.REJECTED,
        S.WITHDRAWN,
    ]


async def test_admin_views_are_enriched_with_the_candidate(env: Env) -> None:
    me, hl = candidate(), admin()
    env.candidates.add_summary(me.account_id, "Dana Haddad")
    application_id = await env.new_application(me, S.SUBMITTED)
    unknown = await env.new_application(candidate())

    page = await env.call(lambda s: s.list_admin(hl, AdminFilters(), None, 20))
    by_id = {item.id: item for item in page.items}
    summary = env.candidates.summaries[me.account_id]
    assert by_id[application_id].candidate is not None
    assert by_id[application_id].candidate.full_name == "Dana Haddad"  # type: ignore[union-attr]
    assert by_id[application_id].candidate.record_id == summary.record_id  # type: ignore[union-attr]
    assert by_id[application_id].candidate.lifecycle_state == "Approved_Active"  # type: ignore[union-attr]
    assert by_id[application_id].candidate_details_available is True
    assert by_id[application_id].candidate_account_id == me.account_id
    # No record for the account: that row alone has no candidate details.
    assert by_id[unknown].candidate is None
    assert by_id[unknown].candidate_details_available is False

    detail = await env.call(lambda s: s.get_admin(hl, application_id))
    assert detail.candidate is not None and detail.candidate.full_name == "Dana Haddad"
    assert detail.submission_marker_at is not None and detail.placement_status is None
    assert len(detail.timeline) == 2


async def test_candidate_lookup_failure_degrades_admin_views(env: Env) -> None:
    me, hl = candidate(), admin()
    env.candidates.add_summary(me.account_id)
    application_id = await env.new_application(me)
    env.candidates.lookup_unavailable = True

    page = await env.call(lambda s: s.list_admin(hl, AdminFilters(), None, 20))
    assert page.items[0].candidate is None
    assert page.items[0].candidate_details_available is False
    assert page.items[0].job is not None  # job details are independent

    detail = await env.call(lambda s: s.get_admin(hl, application_id))
    assert detail.candidate is None and detail.candidate_details_available is False


async def test_candidate_views_never_look_the_candidate_up(env: Env) -> None:
    me = candidate()
    application_id = await env.new_application(me, S.SUBMITTED)
    await env.call(lambda s: s.list_own(me, None, 20))
    await env.call(lambda s: s.get_own(me, application_id))
    assert env.candidates.lookup_calls == []


async def test_role_is_rechecked_in_the_service(env: Env) -> None:
    me, hl = candidate(), admin()
    application_id = await env.new_application(me)
    for session in (me, referrer()):
        with pytest.raises(Forbidden):
            await _list_admin(env, session)
        with pytest.raises(Forbidden):
            await _get_admin(env, session, application_id)
    for session in (hl, referrer()):
        with pytest.raises(Forbidden):
            await _list_own(env, session, None, 20)
        with pytest.raises(Forbidden):
            await _get_own(env, session, application_id)
        with pytest.raises(Forbidden):
            await _own_history(env, session, application_id)
    with pytest.raises(NotFound):
        await env.call(lambda s: s.get_admin(hl, uuid.uuid4()))


def test_admin_and_candidate_schemas_differ() -> None:
    admin_fields = set(ApplicationAdminListItem.model_fields)
    candidate_fields = set(ApplicationCandidateRead.model_fields)
    assert "candidate_account_id" in admin_fields - candidate_fields
    assert "allowed_statuses" in candidate_fields - admin_fields
