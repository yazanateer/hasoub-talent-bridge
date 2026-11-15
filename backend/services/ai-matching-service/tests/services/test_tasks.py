"""MatchTaskService against a real database (rolled back per test)."""

import uuid
from datetime import timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import MatchTaskKind, MatchTaskStatus
from tests.conftest import requires_db
from tests.worker.matching_env import WorkerEnv

pytestmark = [pytest.mark.integration, requires_db]

CANDIDATE = MatchTaskKind.CANDIDATE_CHANGED
JOB = MatchTaskKind.JOB_CHANGED


@pytest.fixture
def env(db_session: AsyncSession) -> WorkerEnv:
    return WorkerEnv(db_session)


async def test_scheduling_stores_a_queued_task_and_sends_its_id(env: WorkerEnv) -> None:
    task_id = await env.task_service.schedule(kind=CANDIDATE, record_id="rec-1")

    assert task_id is not None and env.queue.sent == [task_id]
    task = await env.task(task_id)
    assert (task.kind, task.record_id, task.job_id) == (CANDIDATE, "rec-1", None)
    assert task.status is MatchTaskStatus.QUEUED and task.attempts == 0


async def test_a_target_has_one_pending_task_at_a_time(env: WorkerEnv) -> None:
    """7.7: a duplicate event or an overlapping reconcile schedules nothing new."""
    first = await env.task_service.schedule(kind=JOB, job_id="job-1")
    assert first is not None

    assert await env.task_service.schedule(kind=JOB, job_id="job-1") is None
    assert await env.task_service.claim(first) is not None  # now processing
    assert await env.task_service.schedule(kind=JOB, job_id="job-1") is None
    await env.task_service.enqueue(kind=JOB, record_id=None, job_id="job-1")

    assert env.queue.sent == [first]
    assert len(await env.tasks_of(job_id="job-1")) == 1


async def test_other_targets_and_kinds_are_scheduled_side_by_side(env: WorkerEnv) -> None:
    ids = [
        await env.task_service.schedule(kind=JOB, job_id="job-1"),
        await env.task_service.schedule(kind=JOB, job_id="job-2"),
        await env.task_service.schedule(kind=CANDIDATE, record_id="rec-1"),
        await env.task_service.schedule(kind=MatchTaskKind.PAIR, record_id="rec-1", job_id="job-1"),
    ]

    assert all(ids) and env.queue.sent == ids


@pytest.mark.parametrize("ending", [MatchTaskStatus.DONE, MatchTaskStatus.FAILED])
async def test_a_finished_task_frees_its_target(env: WorkerEnv, ending: MatchTaskStatus) -> None:
    first = await env.task_service.schedule(kind=CANDIDATE, record_id="rec-1")
    assert first is not None
    await env.task_service.claim(first)
    await env.task_service.finish(first, ending)

    second = await env.task_service.schedule(kind=CANDIDATE, record_id="rec-1")

    assert second is not None and second != first


async def test_claim_takes_a_queued_task_once_and_counts_the_attempt(env: WorkerEnv) -> None:
    task_id = await env.task_service.schedule(
        kind=MatchTaskKind.PAIR, record_id="rec-1", job_id="job-1"
    )
    assert task_id is not None

    claimed = await env.task_service.claim(task_id)

    assert claimed is not None
    assert (claimed.id, claimed.kind, claimed.record_id, claimed.job_id, claimed.attempts) == (
        task_id,
        MatchTaskKind.PAIR,
        "rec-1",
        "job-1",
        1,
    )
    assert (await env.task(task_id)).status is MatchTaskStatus.PROCESSING
    # A duplicate delivery, and a message for a task that does not exist.
    assert await env.task_service.claim(task_id) is None
    assert await env.task_service.claim(uuid.uuid4()) is None
    assert (await env.task(task_id)).attempts == 1


async def test_requeue_sends_waiting_tasks_again_and_rescues_stuck_ones(env: WorkerEnv) -> None:
    waiting = await env.task_service.schedule(kind=JOB, job_id="job-1")
    running = await env.task_service.schedule(kind=JOB, job_id="job-2")
    done = await env.task_service.schedule(kind=JOB, job_id="job-3")
    assert waiting and running and done
    await env.task_service.claim(running)
    await env.task_service.claim(done)
    await env.task_service.finish(done, MatchTaskStatus.DONE)
    env.queue.sent.clear()  # as after a restart: the messages are gone

    assert await env.task_service.requeue_pending() == 1
    assert env.queue.sent == [waiting]
    assert (await env.task(running)).status is MatchTaskStatus.PROCESSING

    # Much later the running task is still "processing": it was interrupted.
    env.queue.sent.clear()
    env.now += timedelta(days=30)
    assert await env.task_service.requeue_pending() == 2
    assert set(env.queue.sent) == {waiting, running}
    assert (await env.task(running)).status is MatchTaskStatus.QUEUED
    assert (await env.task(done)).status is MatchTaskStatus.DONE
