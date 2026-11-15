"""MatchWorker against a real database (rolled back per test) with fake peers.

Requirement 7: an event becomes a task, the task becomes stored results, the
previous results stay served and Stale meanwhile, nothing is computed twice for
the same inputs, and a failing computation is retried a bounded number of times.
"""

import asyncio
import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.notes import AiUsableNote
from app.models import (
    CandidateSnapshot,
    JobSnapshot,
    MatchResult,
    MatchTaskKind,
    MatchTaskStatus,
)
from app.services.queue import LocalQueue
from tests.conftest import requires_db
from tests.services.test_matching_service import ADMIN, MID_JOB, STRONG_JOB, WEAK_JOB
from tests.services.test_snapshot_values import _job
from tests.worker.matching_env import MAX_ATTEMPTS, WorkerEnv

pytestmark = [pytest.mark.integration, requires_db]

CANDIDATE = MatchTaskKind.CANDIDATE_CHANGED
JOB = MatchTaskKind.JOB_CHANGED


@pytest.fixture
def env(db_session: AsyncSession) -> WorkerEnv:
    return WorkerEnv(db_session)


async def _schedule(env: WorkerEnv, kind: MatchTaskKind, **target: str) -> uuid.UUID:
    task_id = await env.task_service.schedule(kind=kind, **target)
    assert task_id is not None
    return task_id


# --- candidate_changed (7.1) ------------------------------------------------------


async def test_a_confirmed_cv_is_scored_against_every_open_job(env: WorkerEnv) -> None:
    record_id = await env.candidate()
    strong = await env.job(**STRONG_JOB)
    weak = await env.job(**WEAK_JOB)
    closed = await env.job(status="Closed", **STRONG_JOB)

    task_id = await _schedule(env, CANDIDATE, record_id=record_id)
    assert await env.drain() == 1

    for job_id in (strong, weak):
        result = await env.result(record_id, job_id)
        assert result is not None and result.stale is False and result.failure_count == 0
        assert await env.guidance_row(record_id, job_id) is not None
    assert await env.result(record_id, closed) is None
    assert await env.guidance_row(record_id, None) is not None
    task = await env.task(task_id)
    assert task.status is MatchTaskStatus.DONE and task.attempts == 1


async def test_previous_results_stay_served_and_stale_during_the_recompute(
    env: WorkerEnv,
) -> None:
    """7.1, 7.5"""
    record_id = await env.candidate()
    job_id = await env.job(**STRONG_JOB)
    await _schedule(env, CANDIDATE, record_id=record_id)
    await env.drain()
    first = await env.result(record_id, job_id)
    assert first is not None and first.facts_version_id == "facts-v1"
    first_computed = first.computed_at

    seen: list[tuple[bool, str]] = []

    async def look() -> None:
        row = (
            await env.db.execute(
                select(MatchResult.stale, MatchResult.facts_version_id).where(
                    MatchResult.record_id == record_id, MatchResult.job_id == job_id
                )
            )
        ).one()
        seen.append((row[0], row[1]))

    env.model.on_explain = look
    env.confirm_new_cv(record_id)
    await _schedule(env, CANDIDATE, record_id=record_id)
    await env.drain()

    # While the model was working, the old result was there, labelled Stale.
    assert seen and set(seen) == {(True, "facts-v1")}
    second = await env.result(record_id, job_id)
    assert second is not None and second.stale is False
    assert second.facts_version_id == "facts-v2" and second.computed_at > first_computed
    guidance = await env.guidance_row(record_id, job_id)
    assert guidance is not None and guidance.stale is False
    assert guidance.facts_version_id == "facts-v2"


async def test_unchanged_inputs_are_not_computed_a_second_time(env: WorkerEnv) -> None:
    """7.7"""
    record_id = await env.candidate()
    job_id = await env.job(**STRONG_JOB)
    first_task = await _schedule(env, CANDIDATE, record_id=record_id)
    await env.drain()
    calls = env.model.calls
    first = await env.result(record_id, job_id)
    assert first is not None and calls > 0
    computed_at = first.computed_at

    # The same event again, an event for the job, and a duplicate of the first message.
    await _schedule(env, CANDIDATE, record_id=record_id)
    await _schedule(env, JOB, job_id=job_id)
    env.queue.sent.append(first_task)
    assert await env.drain() == 3

    assert env.model.calls == calls
    again = await env.result(record_id, job_id)
    assert again is not None and again.computed_at == computed_at and again.stale is False
    assert (await env.task(first_task)).attempts == 1


async def test_an_ineligible_candidate_is_synced_but_not_scored(env: WorkerEnv) -> None:
    record_id = await env.candidate()
    job_id = await env.job(**STRONG_JOB)
    await _schedule(env, CANDIDATE, record_id=record_id)
    await env.drain()
    calls = env.model.calls

    env.world.records[record_id] = env.world.records[record_id].model_copy(
        update={"lifecycle_state": "Declined"}
    )
    task_id = await _schedule(env, CANDIDATE, record_id=record_id)
    await env.drain()

    snapshot = await env.db.get(CandidateSnapshot, record_id, populate_existing=True)
    assert snapshot is not None and snapshot.eligible is False
    result = await env.result(record_id, job_id)
    assert result is not None and result.stale is True  # kept, labelled, not recomputed
    assert env.model.calls == calls
    assert (await env.task(task_id)).status is MatchTaskStatus.DONE


async def test_a_record_the_owner_no_longer_returns_is_removed(env: WorkerEnv) -> None:
    """An erased or replaced record: nothing of it may be served or matched again."""
    record_id = await env.candidate()
    job_id = await env.job(**STRONG_JOB)
    await _schedule(env, CANDIDATE, record_id=record_id)
    await env.drain()
    assert await env.result(record_id, job_id) is not None

    del env.world.records[record_id]
    task_id = await _schedule(env, CANDIDATE, record_id=record_id)
    await env.drain()

    assert await env.db.get(CandidateSnapshot, record_id, populate_existing=True) is None
    assert await env.result(record_id, job_id) is None
    assert await env.guidance_row(record_id, None) is None
    assert (await env.task(task_id)).status is MatchTaskStatus.DONE


# --- job_changed (7.2) ------------------------------------------------------------


async def test_a_job_edit_recomputes_every_eligible_candidate(env: WorkerEnv) -> None:
    first = await env.candidate()
    second = await env.candidate(key_skills=["Go", "Rust"], summary="Systems work.")
    unconfirmed = await env.candidate(facts=None)
    job_id = await env.job(**MID_JOB)
    await env.score_all()
    before = {r: await env.result(r, job_id) for r in (first, second)}
    assert all(before.values()) and await env.result(unconfirmed, job_id) is None
    scores = {r: row.score for r, row in before.items() if row is not None}
    general = await env.guidance_row(first, None)
    assert general is not None
    general_computed = general.computed_at

    env.jobs.jobs[job_id] = _job(job_id=job_id, version=4, required_skills=["sql"])
    task_id = await _schedule(env, JOB, job_id=job_id)
    await env.drain()

    for record_id in (first, second):
        result = await env.result(record_id, job_id)
        assert result is not None and result.job_version == 4 and result.stale is False
    # The job now asks only for what both of them show, so both scores rose.
    for record_id in (first, second):
        result = await env.result(record_id, job_id)
        assert result is not None and result.score > scores[record_id]
    assert await env.result(unconfirmed, job_id) is None
    # What open jobs ask for changed, so the general guidance was refreshed too.
    general = await env.guidance_row(first, None)
    assert general is not None and general.stale is False
    assert general.computed_at > general_computed
    assert (await env.task(task_id)).status is MatchTaskStatus.DONE


async def test_a_job_that_was_closed_is_no_longer_scored(env: WorkerEnv) -> None:
    record_id = await env.candidate()
    job_id = await env.job(**STRONG_JOB)
    await _schedule(env, JOB, job_id=job_id)
    await env.drain()
    calls = env.model.explains

    del env.jobs.jobs[job_id]  # the source no longer has it
    await _schedule(env, JOB, job_id=job_id)
    await env.drain()

    job = await env.db.get(JobSnapshot, job_id, populate_existing=True)
    assert job is not None and job.status == "Closed"
    result = await env.result(record_id, job_id)
    assert result is not None and result.stale is True
    assert env.model.explains == calls


async def test_notes_added_since_the_snapshot_are_picked_up(env: WorkerEnv) -> None:
    """AI-usable notes have no event: the compute notices and refreshes the snapshot."""
    record_id = await env.candidate()
    job_id = await env.job(**MID_JOB)
    await _schedule(env, JOB, job_id=job_id)
    await env.drain()
    before = await env.result(record_id, job_id)
    assert before is not None and before.notes_fingerprint == "none"
    score_before = before.score

    env.world.ai_usable[record_id] = [
        AiUsableNote(note_id="note-0", text="Wrote a Golang service.", updated_at=env.now)
    ]
    await env.service.request_recompute(session=ADMIN, job_id=job_id)
    await env.drain()

    after = await env.result(record_id, job_id)
    assert after is not None and after.stale is False
    assert after.notes_fingerprint != "none" and after.score > score_before


# --- recompute on request (4.8) ---------------------------------------------------


async def test_a_requested_recompute_of_a_ranking_runs_and_leaves_guidance_alone(
    env: WorkerEnv,
) -> None:
    record_id = await env.candidate()
    job_id = await env.job(**STRONG_JOB)
    await _schedule(env, CANDIDATE, record_id=record_id)
    await env.drain()
    first = await env.result(record_id, job_id)
    general = await env.guidance_row(record_id, None)
    assert first is not None and general is not None
    computed_at, guides = first.computed_at, env.model.guides

    assert await env.service.request_recompute(session=ADMIN, job_id=job_id) == 1
    stale = await env.result(record_id, job_id)
    assert stale is not None and stale.stale is True
    [task_id] = [task.id for task in await env.tasks_of(kind=JOB, status="queued")]
    await env.drain()

    again = await env.result(record_id, job_id)
    assert again is not None and again.stale is False and again.computed_at > computed_at
    # The job itself did not change: no guidance is thrown away.
    assert env.model.guides == guides
    assert (await env.task(task_id)).status is MatchTaskStatus.DONE


async def test_a_requested_recompute_of_one_pair_touches_only_that_pair(env: WorkerEnv) -> None:
    first = await env.candidate()
    second = await env.candidate()
    job_id = await env.job(**STRONG_JOB)
    await _schedule(env, JOB, job_id=job_id)
    await env.drain()
    other = await env.result(second, job_id)
    assert other is not None
    other_computed = other.computed_at

    await env.service.request_recompute(session=ADMIN, job_id=job_id, record_id=first)
    [task] = await env.tasks_of(kind=MatchTaskKind.PAIR)
    assert (task.record_id, task.job_id) == (first, job_id)
    await env.drain()

    mine = await env.result(first, job_id)
    other = await env.result(second, job_id)
    assert mine is not None and mine.stale is False
    assert other is not None and other.computed_at == other_computed


# --- failures (7.6) ---------------------------------------------------------------


async def test_a_failing_model_keeps_the_last_result_stale_and_retries_are_bounded(
    env: WorkerEnv,
) -> None:
    record_id = await env.candidate()
    job_id = await env.job(**MID_JOB)
    await _schedule(env, CANDIDATE, record_id=record_id)
    await env.drain()
    good = await env.result(record_id, job_id)
    assert good is not None
    good_score, good_computed = good.score, good.computed_at

    env.model.fail = True
    env.confirm_new_cv(record_id)
    task_id = await _schedule(env, CANDIDATE, record_id=record_id)
    explains = env.model.explains
    assert await env.drain() == MAX_ATTEMPTS

    kept = await env.result(record_id, job_id)
    assert kept is not None and kept.stale is True
    assert (kept.score, kept.computed_at, kept.facts_version_id) == (
        good_score,
        good_computed,
        "facts-v1",
    )
    assert kept.failure_count == MAX_ATTEMPTS
    task = await env.task(task_id)
    assert task.status is MatchTaskStatus.FAILED and task.attempts == MAX_ATTEMPTS
    assert env.model.explains - explains == MAX_ATTEMPTS  # one call per attempt, then stop
    assert env.queue.sent == []

    # The provider is back and the next change is computed; the count starts over.
    env.model.fail = False
    await _schedule(env, CANDIDATE, record_id=record_id)
    await env.drain()
    fresh = await env.result(record_id, job_id)
    assert fresh is not None and fresh.stale is False and fresh.failure_count == 0
    assert fresh.facts_version_id == "facts-v2"


async def test_one_failing_pair_does_not_stop_the_others_and_only_it_is_retried(
    env: WorkerEnv,
) -> None:
    record_id = await env.candidate()
    first_job, second_job = sorted([await env.job(**STRONG_JOB), await env.job(**MID_JOB)])
    env.model.fail_explains = 1
    task_id = await _schedule(env, CANDIDATE, record_id=record_id)

    await env.worker.handle(env.queue.sent.pop(0))

    # The first pair failed, the second was computed all the same.
    assert await env.result(record_id, first_job) is None
    assert await env.result(record_id, second_job) is not None
    assert await env.guidance_row(record_id, None) is not None
    task = await env.task(task_id)
    assert task.status is MatchTaskStatus.QUEUED and env.queue.sent == [task_id]

    explains = env.model.explains
    await env.drain()

    assert await env.result(record_id, first_job) is not None
    assert env.model.explains - explains == 3  # the missing pair only, in three languages
    task = await env.task(task_id)
    assert task.status is MatchTaskStatus.DONE and task.attempts == 2


async def test_failing_guidance_is_retried_without_marking_the_score_stale(
    env: WorkerEnv,
) -> None:
    record_id = await env.candidate()
    job_id = await env.job(**STRONG_JOB)
    env.model.fail_guides = 1
    task_id = await _schedule(env, CANDIDATE, record_id=record_id)

    await env.worker.handle(env.queue.sent.pop(0))

    result = await env.result(record_id, job_id)
    assert result is not None and result.stale is False and result.failure_count == 0
    assert await env.guidance_row(record_id, job_id) is None
    await env.drain()
    assert await env.guidance_row(record_id, job_id) is not None
    assert (await env.task(task_id)).attempts == 2


async def test_a_retry_waits_before_it_is_sent_again(env: WorkerEnv) -> None:
    record_id = await env.candidate()
    await env.job(**STRONG_JOB)
    worker = env.new_worker(env.queue, retry_delay_seconds=0.02)
    env.model.fail_explains = 1
    task_id = await _schedule(env, CANDIDATE, record_id=record_id)

    await worker.handle(env.queue.sent.pop(0))
    assert env.queue.sent == []  # not yet
    await asyncio.sleep(0.1)
    assert env.queue.sent == [task_id]

    # A retry still waiting at shutdown is dropped; its task stays queued.
    env.queue.sent.clear()
    env.model.fail_explains = 1
    await worker.handle(task_id)
    await worker.stop()
    await asyncio.sleep(0.1)
    assert env.queue.sent == []
    assert (await env.task(task_id)).status is MatchTaskStatus.QUEUED


# --- timeline_retry ---------------------------------------------------------------


async def test_an_undelivered_override_event_is_delivered_by_a_retry(env: WorkerEnv) -> None:
    record_id = await env.candidate()
    job_id = await env.job(**MID_JOB)
    assert await env.service.compute(record_id=record_id, job_id=job_id) is not None
    env.owner.timeline_available = False
    await env.shortlist.recommend(
        session=ADMIN, job_id=job_id, record_id=record_id, confirm_below_threshold=True
    )
    [task_id] = [task.id for task in await env.tasks_of(kind=MatchTaskKind.TIMELINE_RETRY)]

    await env.worker.handle(env.queue.sent.pop(0))  # the owner is still down
    assert env.owner.timeline_events == []
    assert (await env.task(task_id)).status is MatchTaskStatus.QUEUED

    env.owner.timeline_available = True
    await env.drain()

    assert len(env.owner.timeline_events) == 1
    done = await env.task(task_id)
    assert done.status is MatchTaskStatus.DONE and done.attempts == 2


async def test_delivery_retries_are_bounded_too(env: WorkerEnv) -> None:
    record_id = await env.candidate()
    job_id = await env.job(**MID_JOB)
    assert await env.service.compute(record_id=record_id, job_id=job_id) is not None
    env.owner.timeline_available = False
    await env.shortlist.recommend(
        session=ADMIN, job_id=job_id, record_id=record_id, confirm_below_threshold=True
    )
    [task_id] = [task.id for task in await env.tasks_of(kind=MatchTaskKind.TIMELINE_RETRY)]
    attempts = env.owner.timeline_attempts

    assert await env.drain() == MAX_ATTEMPTS

    assert env.owner.timeline_attempts - attempts == MAX_ATTEMPTS
    assert (await env.task(task_id)).status is MatchTaskStatus.FAILED


# --- the real queue ---------------------------------------------------------------


async def test_an_event_travels_through_the_local_queue_to_stored_results(
    db_session: AsyncSession,
) -> None:
    queue = LocalQueue()
    env = WorkerEnv(db_session, queue=queue)
    record_id = await env.candidate()
    job_id = await env.job(**STRONG_JOB)
    await queue.start(env.worker.handle)
    try:
        task_id = await env.task_service.schedule(kind=CANDIDATE, record_id=record_id)
        await queue.join()
    finally:
        await queue.stop()

    assert task_id is not None
    result = await env.result(record_id, job_id)
    assert result is not None and result.stale is False
    assert (await env.task(task_id)).status is MatchTaskStatus.DONE
