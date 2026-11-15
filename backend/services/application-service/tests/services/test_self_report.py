"""Candidate self-reporting (Requirements 3 and 4)."""

import itertools
import uuid

import pytest

from app.models.enums import ActorKind, ApplicationStatus
from app.services.errors import Forbidden, NotFound, TransitionNotPermitted, ValidationFailed
from app.services.transitions import SELF_REPORT, TERMINAL
from tests.conftest import Env, requires_db
from tests.fakes import admin, candidate

pytestmark = [pytest.mark.integration, requires_db]

S = ApplicationStatus
# How to bring an application to each status, as (self-reports, then admin override).
_PATH: dict[ApplicationStatus, tuple[list[ApplicationStatus], ApplicationStatus | None]] = {
    S.INTERESTED: ([], None),
    S.SUBMITTED: ([S.SUBMITTED], None),
    S.INTERVIEWING: ([S.SUBMITTED, S.INTERVIEWING], None),
    S.OFFER: ([S.SUBMITTED, S.INTERVIEWING, S.OFFER], None),
    S.HIRED: ([S.SUBMITTED, S.INTERVIEWING, S.OFFER, S.HIRED], None),
    S.REJECTED: ([S.SUBMITTED, S.REJECTED], None),
    S.WITHDRAWN: ([S.WITHDRAWN], None),
    S.DECLINED_BY_CANDIDATE: (
        [S.SUBMITTED, S.INTERVIEWING, S.OFFER, S.DECLINED_BY_CANDIDATE],
        None,
    ),
}


async def _application_in(env: Env, me, status: ApplicationStatus) -> uuid.UUID:  # type: ignore[no-untyped-def]
    if status is S.STALE:
        application_id = await env.new_application(me, S.SUBMITTED)
        env.clock.advance(days=30)
        await env.sweep().run_once()
        return application_id
    steps, _ = _PATH[status]
    return await env.new_application(me, *steps)


async def test_i_submitted_sets_submitted_and_the_submission_marker(env: Env) -> None:
    me = candidate()
    application_id = await env.new_application(me)
    env.clock.advance(hours=2)

    result = await env.report(me, application_id, S.SUBMITTED)

    assert result.status is S.SUBMITTED
    assert result.allowed_statuses == [S.INTERVIEWING, S.REJECTED, S.WITHDRAWN]
    row = await env.row(application_id)
    assert row.submission_marker_at == env.clock.now
    assert row.status_changed_at == env.clock.now
    assert row.cycle_started_at == env.clock.now and row.nudge_cycle == 1
    entries = await env.timeline(application_id)
    assert [(e.from_status, e.to_status) for e in entries] == [
        (None, S.INTERESTED),
        (S.INTERESTED, S.SUBMITTED),
    ]
    assert entries[-1].actor_id == str(me.account_id)
    assert entries[-1].actor_kind is ActorKind.CANDIDATE and entries[-1].is_override is False


async def test_walk_the_full_path_to_hired(env: Env) -> None:
    me = candidate()
    application_id = await env.new_application(me)
    for status in (S.SUBMITTED, S.INTERVIEWING, S.OFFER, S.HIRED):
        env.clock.advance(days=1)
        assert (await env.report(me, application_id, status)).status is status
    entries = await env.timeline(application_id)
    assert [e.to_status for e in entries] == [
        S.INTERESTED,
        S.SUBMITTED,
        S.INTERVIEWING,
        S.OFFER,
        S.HIRED,
    ]
    assert (await env.report(me, application_id, S.HIRED)).allowed_statuses == []


@pytest.mark.parametrize(
    ("frm", "to"),
    [
        (frm, to)
        for frm, to in itertools.product(S, S)
        if frm is not to and to is not S.STALE and (frm, to) not in SELF_REPORT
    ],
)
async def test_every_forbidden_pair_is_a_conflict_that_writes_nothing(
    env: Env, frm: ApplicationStatus, to: ApplicationStatus
) -> None:
    me = candidate()
    application_id = await _application_in(env, me, frm)
    before = await env.row(application_id)
    entries_before = len(await env.timeline(application_id))
    env.clock.advance(hours=1)

    with pytest.raises(TransitionNotPermitted) as exc_info:
        await env.report(me, application_id, to)

    assert exc_info.value.current_status == frm.value
    after = await env.row(application_id)
    assert after.status is frm
    assert after.status_changed_at == before.status_changed_at
    assert len(await env.timeline(application_id)) == entries_before


@pytest.mark.parametrize("status", [s for s in S if s is not S.STALE])
async def test_reporting_the_current_status_is_a_no_op(env: Env, status: ApplicationStatus) -> None:
    me = candidate()
    application_id = await _application_in(env, me, status)
    before = await env.row(application_id)
    entries_before = len(await env.timeline(application_id))
    env.clock.advance(hours=1)

    result = await env.report(me, application_id, status)

    assert result.status is status
    after = await env.row(application_id)
    assert after.status_changed_at == before.status_changed_at
    assert after.nudge_cycle == before.nudge_cycle
    assert len(await env.timeline(application_id)) == entries_before


async def test_another_candidates_application_is_not_found_and_unchanged(env: Env) -> None:
    owner = candidate()
    application_id = await env.new_application(owner)
    with pytest.raises(NotFound):
        await env.report(candidate(), application_id, S.SUBMITTED)
    with pytest.raises(NotFound):
        await env.report(owner, uuid.uuid4(), S.SUBMITTED)
    assert (await env.row(application_id)).status is S.INTERESTED
    assert len(await env.timeline(application_id)) == 1


async def test_stale_can_never_be_requested(env: Env) -> None:
    me = candidate()
    application_id = await env.new_application(me, S.SUBMITTED)
    with pytest.raises(ValidationFailed) as exc_info:
        await env.report(me, application_id, S.STALE)
    assert exc_info.value.fields == ["status"]
    assert (await env.row(application_id)).status is S.SUBMITTED


async def test_self_report_works_on_a_closed_job_without_consulting_it(env: Env) -> None:
    me = candidate()
    application_id = await env.new_application(me)
    job_id = (await env.row(application_id)).job_id
    env.jobs.set_open(job_id, False)
    env.jobs.get_job_calls.clear()

    result = await env.report(me, application_id, S.SUBMITTED)

    assert result.status is S.SUBMITTED
    assert result.job is not None and result.job.is_open is False
    assert env.jobs.get_job_calls == []  # the decision never asked whether the job is open


@pytest.mark.parametrize("terminal", sorted(TERMINAL))
async def test_terminal_statuses_reject_every_self_report(
    env: Env, terminal: ApplicationStatus
) -> None:
    me = candidate()
    application_id = await _application_in(env, me, terminal)
    for target in S:
        if target in (terminal, S.STALE):
            continue
        with pytest.raises(TransitionNotPermitted):
            await env.report(me, application_id, target)
    assert (await env.row(application_id)).status is terminal


async def test_only_a_candidate_can_self_report(env: Env) -> None:
    me = candidate()
    application_id = await env.new_application(me)
    with pytest.raises(Forbidden):
        await env.report(admin(me.account_id), application_id, S.SUBMITTED)
    assert (await env.row(application_id)).status is S.INTERESTED


async def test_submission_marker_is_set_once_and_never_cleared(env: Env) -> None:
    me = candidate()
    application_id = await env.new_application(me, S.SUBMITTED)
    marker = (await env.row(application_id)).submission_marker_at
    for status in (S.INTERVIEWING, S.OFFER, S.WITHDRAWN):
        env.clock.advance(days=1)
        await env.report(me, application_id, status)
        assert (await env.row(application_id)).submission_marker_at == marker


async def test_leaving_submitted_ends_the_cycle(env: Env) -> None:
    me = candidate()
    application_id = await env.new_application(me, S.SUBMITTED, S.INTERVIEWING)
    row = await env.row(application_id)
    assert row.cycle_started_at is None and row.needs_attention_since is None
