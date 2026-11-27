"""The INSIGHTS_REFRESH task (skill-gap-insights task 3.6; requirements 6.2, 6.3).

The worker schedules one Community_Insights refresh after the match tasks that
change results, never a second while one is pending, and the reconciler schedules
one on every pass. A failed refresh rolls back, so the last counts stay served.
Real services and database (rolled back per test), fake peers.
"""

import logging
from datetime import datetime

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CommunitySkillStat, InsightsRun, MatchTaskKind, MatchTaskStatus
from tests.conftest import requires_db
from tests.services.test_matching_service import ADMIN, MID_JOB, STRONG_JOB
from tests.worker.matching_env import MAX_ATTEMPTS, WorkerEnv

pytestmark = [pytest.mark.integration, requires_db]

REFRESH = MatchTaskKind.INSIGHTS_REFRESH


@pytest.fixture
def env(db_session: AsyncSession) -> WorkerEnv:
    return WorkerEnv(db_session)


async def _refreshes(env: WorkerEnv, status: MatchTaskStatus | None = None) -> int:
    where = {"kind": REFRESH} if status is None else {"kind": REFRESH, "status": status}
    return len(await env.tasks_of(**where))


async def _runs(env: WorkerEnv) -> int:
    return int(await env.db.scalar(select(func.count()).select_from(InsightsRun)) or 0)


async def _stats(env: WorkerEnv) -> dict[str, tuple[int, ...]]:
    rows = await env.db.scalars(
        select(CommunitySkillStat).execution_options(populate_existing=True)
    )
    return {
        row.skill: (
            row.jobs_required,
            row.jobs_nice_to_have,
            row.candidates_required_gap,
            row.candidates_any_gap,
            row.candidates_have,
        )
        for row in rows.all()
    }


async def _handle_next(env: WorkerEnv) -> None:
    await env.worker.handle(env.queue.sent.pop(0))


# --- scheduling after match tasks (6.2) -----------------------------------------------


@pytest.mark.parametrize(
    "kind", [MatchTaskKind.CANDIDATE_CHANGED, MatchTaskKind.JOB_CHANGED, MatchTaskKind.PAIR]
)
async def test_each_result_changing_task_schedules_one_refresh(
    env: WorkerEnv, kind: MatchTaskKind
) -> None:
    record_id = await env.candidate()
    job_id = await env.job(**STRONG_JOB)
    target = {
        MatchTaskKind.CANDIDATE_CHANGED: {"record_id": record_id},
        MatchTaskKind.JOB_CHANGED: {"job_id": job_id},
        MatchTaskKind.PAIR: {"record_id": record_id, "job_id": job_id},
    }[kind]
    await env.task_service.schedule(kind=kind, **target)

    await _handle_next(env)

    assert await _refreshes(env, MatchTaskStatus.QUEUED) == 1
    assert [(await env.task(task_id)).kind for task_id in env.queue.sent] == [REFRESH]


async def test_several_match_tasks_schedule_one_refresh_and_it_builds_the_counts(
    env: WorkerEnv,
) -> None:
    first = await env.candidate()
    second = await env.candidate()
    job_id = await env.job(**STRONG_JOB)
    await env.task_service.schedule(kind=MatchTaskKind.CANDIDATE_CHANGED, record_id=first)
    await env.task_service.schedule(kind=MatchTaskKind.CANDIDATE_CHANGED, record_id=second)
    await env.task_service.schedule(kind=MatchTaskKind.JOB_CHANGED, job_id=job_id)

    for _ in range(3):
        await _handle_next(env)

    # One refresh is pending however many match tasks finished before it ran.
    assert await _refreshes(env) == 1
    assert await env.match_messages() == []
    assert await _runs(env) == 0

    await env.drain()

    assert env.refreshes_handled == 1
    assert await _refreshes(env, MatchTaskStatus.DONE) == 1
    assert await _runs(env) == 1
    run = await env.db.scalar(select(InsightsRun))
    assert run is not None and (run.open_jobs, run.eligible_candidates) == (1, 2)
    assert await _stats(env)


async def test_a_refresh_and_other_tasks_schedule_no_refresh_of_their_own(env: WorkerEnv) -> None:
    await env.task_service.schedule(kind=REFRESH)
    await env.task_service.schedule(kind=MatchTaskKind.TIMELINE_RETRY)

    await env.drain()

    # The refresh ran once and nothing scheduled another; drain would also stop a loop.
    assert env.refreshes_handled == 1
    assert await _refreshes(env) == 1
    assert env.queue.sent == []


async def test_a_new_refresh_is_scheduled_once_the_last_one_has_run(env: WorkerEnv) -> None:
    record_id = await env.candidate()
    await env.job(**STRONG_JOB)
    await env.score_all()
    assert await _refreshes(env, MatchTaskStatus.DONE) == 1

    env.confirm_new_cv(record_id)
    await env.task_service.schedule(kind=MatchTaskKind.CANDIDATE_CHANGED, record_id=record_id)
    await env.drain()

    assert await _refreshes(env, MatchTaskStatus.DONE) == 2
    assert await _runs(env) == 2


async def test_a_match_task_that_gives_up_still_schedules_a_refresh(env: WorkerEnv) -> None:
    record_id = await env.candidate()
    await env.job(**MID_JOB)
    env.model.fail = True
    task_id = await env.task_service.schedule(
        kind=MatchTaskKind.CANDIDATE_CHANGED, record_id=record_id
    )
    assert task_id is not None

    # A retry is not a finish: no refresh until the last attempt.
    await _handle_next(env)
    assert (await env.task(task_id)).status is MatchTaskStatus.QUEUED
    assert await _refreshes(env) == 0

    assert await env.drain() == MAX_ATTEMPTS - 1

    assert (await env.task(task_id)).status is MatchTaskStatus.FAILED
    assert await _refreshes(env) == 1 and env.refreshes_handled == 1


async def test_a_refresh_that_cannot_be_scheduled_does_not_fail_the_task(
    env: WorkerEnv, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    record_id = await env.candidate()
    await env.job(**STRONG_JOB)
    task_id = await env.task_service.schedule(
        kind=MatchTaskKind.CANDIDATE_CHANGED, record_id=record_id
    )
    assert task_id is not None
    schedule = env.task_service.schedule

    async def refuse_refresh(**target: object) -> object:
        if target.get("kind") is REFRESH:
            raise RuntimeError("database busy")
        return await schedule(**target)  # type: ignore[arg-type]

    monkeypatch.setattr(env.task_service, "schedule", refuse_refresh)

    with caplog.at_level(logging.ERROR, logger="app.worker.match_worker"):
        await _handle_next(env)

    assert (await env.task(task_id)).status is MatchTaskStatus.DONE
    assert await _refreshes(env) == 0
    assert "could not schedule an insights refresh" in caplog.text


# --- the reconciler (6.2) -------------------------------------------------------------


async def test_every_reconcile_pass_schedules_a_refresh_unless_one_is_pending(
    env: WorkerEnv,
) -> None:
    first = await env.reconciler.run_once()
    second = await env.reconciler.run_once()

    assert (first.refresh_scheduled, second.refresh_scheduled) == (True, False)
    assert await _refreshes(env) == 1

    await env.drain()
    third = await env.reconciler.run_once()

    assert third.refresh_scheduled is True
    assert await _refreshes(env, MatchTaskStatus.QUEUED) == 1


# --- failure and freshness (6.2, 6.3) -------------------------------------------------


async def test_a_failed_refresh_keeps_the_last_counts_and_is_logged(
    env: WorkerEnv, caplog: pytest.LogCaptureFixture
) -> None:
    await env.candidate()
    await env.job(**STRONG_JOB)
    await env.score_all()
    before = await _stats(env)
    assert before and await _runs(env) == 1
    last = await env.community.read(session=ADMIN)

    def broken_clock() -> datetime:
        # Called after the old rows are deleted and the new ones added: a late failure.
        raise RuntimeError("clock unavailable")

    env.community._clock = broken_clock
    task_id = await env.task_service.schedule(kind=REFRESH)
    assert task_id is not None

    with caplog.at_level(logging.WARNING, logger="app.worker.match_worker"):
        await env.drain()

    task = await env.task(task_id)
    assert task.status is MatchTaskStatus.FAILED and task.attempts == MAX_ATTEMPTS
    assert "insights_refresh" in caplog.text and "giving up" in caplog.text
    assert await _stats(env) == before
    assert await _runs(env) == 1
    kept = await env.community.read(session=ADMIN)
    assert (kept.computed_at, kept.skills) == (last.computed_at, last.skills)

    # The next reconcile pass schedules a new refresh; until it runs, the page says so.
    assert (await env.reconciler.run_once()).refresh_scheduled is True
    assert (await env.community.read(session=ADMIN)).updating is True


async def test_updating_is_true_while_a_refresh_is_pending(env: WorkerEnv) -> None:
    record_id = await env.candidate()
    await env.job(**STRONG_JOB)
    await env.task_service.schedule(kind=MatchTaskKind.CANDIDATE_CHANGED, record_id=record_id)

    await _handle_next(env)
    assert (await env.community.read(session=ADMIN)).updating is True

    await env.drain()
    view = await env.community.read(session=ADMIN)
    assert view.updating is False and view.computed_at is not None
