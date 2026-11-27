"""Reconciler against a real database (rolled back per test) with fake peers.

It schedules what the events missed (7.1, 7.2, 7.5) and nothing else: the worker
does the computing, here by draining the recorded queue.
"""

from datetime import timedelta

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.candidate_profiles import ProfilePage
from app.clients.notes import AiUsableNote
from app.models import CandidateSnapshot, JobSnapshot, MatchResult, MatchTaskKind
from tests.conftest import requires_db
from tests.services.test_matching_service import ADMIN, MID_JOB, STRONG_JOB
from tests.services.test_snapshot_values import _job, _profile
from tests.worker.matching_env import MAX_ATTEMPTS, WorkerEnv

pytestmark = [pytest.mark.integration, requires_db]


@pytest.fixture
def env(db_session: AsyncSession) -> WorkerEnv:
    return WorkerEnv(db_session)


async def _settled(env: WorkerEnv, job: dict[str, list[str]] | None = None) -> tuple[str, str]:
    """A candidate and a job, synced, scored, and one full pass behind us."""
    record_id = await env.candidate()
    job_id = await env.job(**(job or STRONG_JOB))
    await env.score_all()
    assert await env.result(record_id, job_id) is not None
    report = await env.reconciler.run_once()
    assert report.full is True and await env.match_messages() == []
    await env.drain()  # the pass's Community_Insights refresh
    return record_id, job_id


async def test_the_first_pass_schedules_everything_the_owners_have(env: WorkerEnv) -> None:
    """A fresh service, or one that was down: no event was ever received."""
    env.world.records["rec-new"] = _profile(record_id="rec-new")
    env.jobs.jobs["job-new"] = _job(job_id="job-new", **STRONG_JOB)

    report = await env.reconciler.run_once()

    assert (report.full, report.jobs_scheduled, report.candidates_scheduled) == (True, 1, 1)
    # Jobs before candidates, so the candidate is scored against a known job.
    kinds = [(await env.task(task_id)).kind for task_id in env.queue.sent]
    assert kinds == [
        MatchTaskKind.JOB_CHANGED,
        MatchTaskKind.CANDIDATE_CHANGED,
        MatchTaskKind.INSIGHTS_REFRESH,
    ]
    await env.drain()
    result = await env.result("rec-new", "job-new")
    assert result is not None and result.stale is False
    assert await env.guidance_row("rec-new", None) is not None


async def test_a_pass_over_unchanged_data_schedules_nothing(env: WorkerEnv) -> None:
    await _settled(env)
    calls = env.model.calls

    report = await env.reconciler.run_once()

    assert report.full is False
    assert (report.jobs_scheduled, report.candidates_scheduled, report.pairs_scheduled) == (0, 0, 0)
    assert await env.match_messages() == [] and env.model.calls == calls
    # The owner was asked only for what changed since the pass before.
    since, _ = env.world.profiles.list_calls[-1]
    assert since is not None


async def test_a_missed_confirmation_is_healed_by_the_next_pass(env: WorkerEnv) -> None:
    """7.1 without the event."""
    record_id, job_id = await _settled(env)

    env.confirm_new_cv(record_id)  # candidate-service's notification never arrived
    report = await env.reconciler.run_once()

    assert report.full is False and report.candidates_scheduled == 1
    [task] = await env.tasks_of(kind=MatchTaskKind.CANDIDATE_CHANGED, status="queued")
    assert task.record_id == record_id
    await env.drain()
    result = await env.result(record_id, job_id)
    assert result is not None and result.stale is False
    assert result.facts_version_id == "facts-v2"


async def test_a_missed_job_edit_is_healed_by_the_next_pass(env: WorkerEnv) -> None:
    """7.2 without the event."""
    record_id, job_id = await _settled(env, MID_JOB)

    env.jobs.jobs[job_id] = _job(
        job_id=job_id, version=4, required_skills=["sql"], updated_at=env.now
    )
    report = await env.reconciler.run_once()

    assert report.jobs_scheduled == 1 and report.candidates_scheduled == 0
    await env.drain()
    result = await env.result(record_id, job_id)
    assert result is not None and result.job_version == 4 and result.stale is False


async def test_what_is_already_scheduled_is_not_scheduled_again(env: WorkerEnv) -> None:
    """7.7"""
    record_id, _ = await _settled(env)
    env.confirm_new_cv(record_id)

    first = await env.reconciler.run_once()
    second = await env.reconciler.run_once()

    assert (first.candidates_scheduled, second.candidates_scheduled) == (1, 0)
    # The waiting task's and the waiting refresh's messages were sent again, harmlessly.
    assert second.requeued == 2
    assert (first.refresh_scheduled, second.refresh_scheduled) == (True, False)
    assert len(await env.tasks_of(kind=MatchTaskKind.CANDIDATE_CHANGED, status="queued")) == 1
    calls = env.model.explains
    await env.drain()
    assert env.model.explains - calls == 3  # computed once, in three languages


async def test_changed_notes_are_noticed_without_any_event(env: WorkerEnv) -> None:
    record_id, job_id = await _settled(env, MID_JOB)
    await env.note(record_id, "Wrote a Golang service.")  # the snapshot now holds notes
    await env.reconciler.run_once()
    await env.drain()

    env.world.ai_usable[record_id].append(
        AiUsableNote(note_id="note-1", text="Also knows Kafka.", updated_at=env.now)
    )
    report = await env.reconciler.run_once()

    assert report.full is False and report.candidates_scheduled == 1
    await env.drain()
    snapshot = await env.db.get(CandidateSnapshot, record_id, populate_existing=True)
    result = await env.result(record_id, job_id)
    assert snapshot is not None and result is not None
    assert result.stale is False and result.notes_fingerprint == snapshot.notes_fingerprint


async def test_a_full_pass_notices_a_first_note_and_what_the_owners_dropped(
    env: WorkerEnv,
) -> None:
    kept, job_id = await _settled(env)
    erased = await env.candidate()
    await env.score_all()
    assert await env.result(erased, job_id) is not None

    env.world.ai_usable[kept] = [
        AiUsableNote(note_id="note-0", text="Wrote a Golang service.", updated_at=env.now)
    ]
    del env.world.records[erased]
    # An incremental pass sees neither the first note nor the erased record.
    incremental = await env.reconciler.run_once()
    assert (incremental.full, incremental.candidates_scheduled) == (False, 0)

    report = await env.new_reconciler().run_once()

    assert report.full is True and report.candidates_scheduled == 2
    await env.drain()
    assert await env.db.get(CandidateSnapshot, erased, populate_existing=True) is None
    assert await env.result(erased, job_id) is None
    result = await env.result(kept, job_id)
    assert result is not None and result.stale is False and result.notes_fingerprint != "none"


async def test_a_job_that_left_the_open_list_is_noticed_on_every_pass(env: WorkerEnv) -> None:
    """job-service's list has no `updated_since`: paused, closed or expired jobs just vanish."""
    record_id, job_id = await _settled(env)
    gone = await env.job(**STRONG_JOB)
    await env.score_all()
    assert await env.result(record_id, gone) is not None

    del env.jobs.jobs[gone]
    report = await env.reconciler.run_once()  # an incremental pass, not a full one

    assert report.full is False and report.jobs_scheduled == 1
    await env.drain()
    job = await env.db.get(JobSnapshot, gone, populate_existing=True)
    assert job is not None and job.status == "Closed"
    result = await env.result(record_id, gone)
    assert result is not None and result.stale is True  # kept, labelled, not served as open
    kept = await env.result(record_id, job_id)
    assert kept is not None and kept.stale is False


async def test_a_full_pass_schedules_stale_results_nothing_else_will_replace(
    env: WorkerEnv,
) -> None:
    """A recompute asked for while the target was being processed was dropped."""
    record_id, job_id = await _settled(env)
    other = await env.candidate()
    await env.score_all()
    await env.db.execute(update(MatchResult).where(MatchResult.job_id == job_id).values(stale=True))
    # This one failed as often as a task may: left until its inputs change (7.6).
    await env.db.execute(
        update(MatchResult).where(MatchResult.record_id == other).values(failure_count=MAX_ATTEMPTS)
    )
    await env.db.commit()

    assert (await env.reconciler.run_once()).pairs_scheduled == 0  # not on an incremental pass
    report = await env.new_reconciler().run_once()

    assert report.pairs_scheduled == 1
    [target] = [(t.record_id, t.job_id) for t in await env.tasks_of(kind=MatchTaskKind.PAIR)]
    assert target == (record_id, job_id)
    await env.drain()
    healed = await env.result(record_id, job_id)
    left = await env.result(other, job_id)
    assert healed is not None and healed.stale is False
    assert left is not None and left.stale is True

    # An HL_Admin can still ask for it.
    await env.service.request_recompute(session=ADMIN, job_id=job_id, record_id=other)
    await env.drain()
    left = await env.result(other, job_id)
    assert left is not None and left.stale is False and left.failure_count == 0


async def test_a_pass_that_fails_is_repeated_in_full(env: WorkerEnv) -> None:
    record_id, _ = await _settled(env)
    env.confirm_new_cv(record_id)
    env.now += timedelta(minutes=5)

    class Down:
        async def list_profiles(self, **_: object) -> ProfilePage:
            raise ConnectionError("candidate-service is down")

    broken = env.new_reconciler(profiles=Down())
    with pytest.raises(ConnectionError):
        await broken.run_once()
    assert await env.tasks_of(kind=MatchTaskKind.CANDIDATE_CHANGED, status="queued") == []

    # The owner is back: the same reconciler still starts from scratch.
    broken._profiles = env.world.profiles
    report = await broken.run_once()

    assert report.full is True and report.candidates_scheduled == 1
