"""Apply: record Interested and return the link (Requirements 1 and 2)."""

import asyncio
import uuid

import pytest

from app.clients.candidate import LifecycleOutcome, LifecycleState, NoRecord
from app.models.enums import ActorKind, ApplicationStatus
from app.services.errors import ApplyNotAvailable, Forbidden, JobNotOpen, NotFound
from tests.conftest import Env, requires_db
from tests.fakes import admin, candidate, referrer

pytestmark = [pytest.mark.integration, requires_db]

S = ApplicationStatus


async def test_apply_creates_interested_with_one_timeline_entry_and_returns_the_link(
    env: Env,
) -> None:
    me = candidate()
    job = env.jobs.add()

    result = await env.apply(me, job.id)

    assert result.created is True
    assert result.application_link == job.application_link
    assert result.job_is_open is True
    assert result.application.status is S.INTERESTED
    assert result.application.job_id == job.id
    assert result.application.allowed_statuses == [S.SUBMITTED, S.WITHDRAWN]
    assert result.application.job is not None
    assert result.application.job.title == job.title

    row = await env.row(result.application.id)
    assert row.candidate_account_id == me.account_id
    assert row.status is S.INTERESTED
    assert row.created_at == row.status_changed_at == env.clock.now
    assert row.submission_marker_at is None and row.cycle_started_at is None

    (entry,) = await env.timeline(row.id)
    assert entry.from_status is None and entry.to_status is S.INTERESTED
    assert entry.actor_id == str(me.account_id)
    assert entry.actor_kind is ActorKind.CANDIDATE
    assert entry.is_override is False
    assert entry.created_at == env.clock.now
    # The eligibility check used the caller's own bearer token.
    assert env.candidates.lifecycle_calls == ["bearer-token"]


async def test_second_apply_returns_the_same_row_and_writes_nothing(env: Env) -> None:
    me = candidate()
    job = env.jobs.add()
    first = await env.apply(me, job.id)
    env.clock.advance(hours=1)

    second = await env.apply(me, job.id)

    assert second.created is False
    assert second.application.id == first.application.id
    assert second.application_link == job.application_link
    assert len(await env.rows()) == 1
    assert len(await env.timeline(first.application.id)) == 1
    # An existing application needs no second eligibility check.
    assert len(env.candidates.lifecycle_calls) == 1


async def test_existing_application_is_returned_even_when_the_job_closed(env: Env) -> None:
    me = candidate()
    job = env.jobs.add()
    first = await env.apply(me, job.id)
    env.jobs.set_open(job.id, False)

    again = await env.apply(me, job.id)

    assert again.created is False and again.application.id == first.application.id
    assert again.job_is_open is False


async def test_twenty_concurrent_applies_create_one_row(env: Env) -> None:
    me = candidate()
    job = env.jobs.add()

    results = await asyncio.gather(*(env.apply(me, job.id) for _ in range(20)))

    assert len({r.application.id for r in results}) == 1
    assert sum(r.created for r in results) == 1
    (row,) = await env.rows()
    assert len(await env.timeline(row.id)) == 1


@pytest.mark.parametrize("reason", ["Paused", "Closed", "expired"])
async def test_job_not_open_is_a_conflict_and_writes_nothing(env: Env, reason: str) -> None:
    # Paused, Closed and an expired Open job all read as is_open = false.
    job = env.jobs.add(is_open=False, title=reason)
    with pytest.raises(JobNotOpen) as exc_info:
        await env.apply(candidate(), job.id)
    assert exc_info.value.code == "job_not_open"
    assert await env.rows() == []


async def test_unknown_job_is_not_found(env: Env) -> None:
    with pytest.raises(NotFound):
        await env.apply(candidate(), uuid.uuid4())
    assert await env.rows() == []


@pytest.mark.parametrize(
    "outcome",
    [
        LifecycleState("Registered"),
        LifecycleState("Under_Review"),
        LifecycleState("One_on_One_Scheduled"),
        LifecycleState("Placed"),
        LifecycleState("Declined"),
        NoRecord(),
    ],
)
async def test_ineligible_candidate_is_forbidden(env: Env, outcome: LifecycleOutcome) -> None:
    env.candidates.lifecycle = outcome
    with pytest.raises(ApplyNotAvailable) as exc_info:
        await env.apply(candidate(), env.jobs.add().id)
    assert exc_info.value.code == "apply_not_available"
    assert await env.rows() == []


async def test_eligibility_is_checked_before_the_job_being_open(env: Env) -> None:
    env.candidates.lifecycle = LifecycleState("Registered")
    with pytest.raises(ApplyNotAvailable):
        await env.apply(candidate(), env.jobs.add(is_open=False).id)


async def test_job_state_and_link_come_from_the_job_contract_on_every_apply(env: Env) -> None:
    me = candidate()
    job = env.jobs.add()
    await env.apply(me, job.id)
    await env.apply(me, job.id)
    assert env.jobs.get_job_calls == [job.id, job.id]
    # Nothing of the job is stored: the row has the id only.
    row = (await env.rows())[0]
    stored = {c.name for c in row.__table__.columns}
    assert not stored & {"title", "company_name", "application_link", "is_open"}


async def test_no_score_is_consulted_and_none_is_returned(env: Env) -> None:
    result = await env.apply(candidate(), env.jobs.add().id)
    dumped = result.model_dump_json()
    assert "score" not in dumped and "band" not in dumped


@pytest.mark.parametrize("session", [admin(), referrer()])
async def test_only_a_candidate_may_apply(env: Env, session) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(Forbidden):
        await env.apply(session, env.jobs.add().id)
    assert await env.rows() == []
    assert env.jobs.get_job_calls == []
