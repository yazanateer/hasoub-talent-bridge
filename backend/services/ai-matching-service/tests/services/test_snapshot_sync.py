"""SnapshotSync against a real database (rolled back per test) with fake clients."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.candidate import CandidateServiceUnavailableError
from app.clients.notes import AiUsableNote
from app.models import Band, CandidateSnapshot, CvGuidance, JobSnapshot, MatchResult
from app.services.snapshot import SnapshotSync
from tests.conftest import requires_db
from tests.fakes import FakeCandidateWorld, FakeJobs, RecordingEmbeddings
from tests.services.test_snapshot_values import _job, _profile

pytestmark = [pytest.mark.integration, requires_db]

NOW = datetime(2026, 11, 13, 12, 0, tzinfo=UTC)


class Env:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.world = FakeCandidateWorld()
        self.jobs = FakeJobs()
        self.embeddings = RecordingEmbeddings()
        self.now = NOW
        self.sync = SnapshotSync(
            db,
            profiles=self.world.profiles,
            notes=self.world.notes,
            jobs=self.jobs,
            embeddings=self.embeddings,
            clock=self._tick,
        )

    def _tick(self) -> datetime:
        self.now += timedelta(seconds=1)
        return self.now

    def add_candidate(self, **kwargs: Any) -> str:
        record_id = f"rec-{uuid.uuid4()}"
        self.world.records[record_id] = _profile(record_id=record_id, **kwargs)
        return record_id

    def add_job(self, **kwargs: Any) -> str:
        job_id = f"job-{uuid.uuid4()}"
        self.jobs.jobs[job_id] = _job(job_id=job_id, **kwargs)
        return job_id

    def note(self, record_id: str, body: str) -> None:
        notes = self.world.ai_usable.setdefault(record_id, [])
        notes.append(AiUsableNote(note_id=f"note-{len(notes)}", text=body, updated_at=self.now))

    async def result(self, record_id: str, job_id: str, *, stale: bool = False) -> MatchResult:
        row = MatchResult(
            id=uuid.uuid4(),
            record_id=record_id,
            job_id=job_id,
            score=61,
            band=Band.POSSIBLE_FIT,
            explanation={},
            components={},
            facts_version_id="facts-v1",
            job_version=3,
            notes_fingerprint="none",
            stale=stale,
            computed_at=NOW,
        )
        self.db.add(row)
        await self.db.commit()
        return row

    async def guidance(self, record_id: str, job_id: str | None) -> CvGuidance:
        row = CvGuidance(
            id=uuid.uuid4(),
            record_id=record_id,
            job_id=job_id,
            items=[],
            facts_version_id="facts-v1",
            job_version=3 if job_id else None,
            computed_at=NOW,
        )
        self.db.add(row)
        await self.db.commit()
        return row

    async def stale(self, row: MatchResult | CvGuidance) -> bool:
        await self.db.refresh(row)
        return row.stale


@pytest.fixture
def env(db_session: AsyncSession) -> Env:
    return Env(db_session)


# --- candidates ------------------------------------------------------------------


async def test_sync_candidate_creates_the_snapshot_with_generated_columns(env: Env) -> None:
    record_id = env.add_candidate()
    env.note(record_id, "Showed Terraform in the interview.")

    snapshot = await env.sync.sync_candidate(record_id)

    assert snapshot is not None and snapshot.record_id == record_id
    assert snapshot.eligible is True and snapshot.facts_version_id == "facts-v1"
    assert snapshot.skills == ["docker", "fastapi", "kubernetes", "python", "sql", "terraform"]
    assert snapshot.location_norm == "haifa" and snapshot.years_experience == 2
    assert snapshot.notes_fingerprint != "none" and snapshot.synced_at > NOW
    assert len(list(snapshot.embedding)) == 1024
    assert env.embeddings.inputs == [snapshot.search_text]
    assert env.embeddings.ids == [{"record_id": record_id, "job_id": None}]
    # The generated tsvector and the GIN-indexed array answer real queries.
    by_text = await env.db.scalar(
        select(func.count())
        .select_from(CandidateSnapshot)
        .where(
            CandidateSnapshot.record_id == record_id,
            text("search_tsv @@ to_tsquery('simple', 'terraform & fastapi')"),
        )
    )
    by_skill = await env.db.scalar(
        select(func.count())
        .select_from(CandidateSnapshot)
        .where(
            CandidateSnapshot.record_id == record_id,
            CandidateSnapshot.skills.contains(["kubernetes", "python"]),
        )
    )
    assert (by_text, by_skill) == (1, 1)


async def test_sync_candidate_updates_in_place(env: Env) -> None:
    record_id = env.add_candidate()
    first = await env.sync.sync_candidate(record_id)
    assert first is not None
    first_synced = first.synced_at

    env.world.records[record_id] = _profile(record_id=record_id, location="Nazareth")
    second = await env.sync.sync_candidate(record_id)

    assert second is not None and second.location_norm == "nazareth"
    assert second.synced_at > first_synced
    count = await env.db.scalar(
        select(func.count())
        .select_from(CandidateSnapshot)
        .where(CandidateSnapshot.record_id == record_id)
    )
    assert count == 1


async def test_ineligible_candidates_are_stored_as_not_eligible(env: Env) -> None:
    declined = env.add_candidate(lifecycle_state="Declined")
    unconfirmed = env.add_candidate(facts=None)

    for record_id in (declined, unconfirmed):
        snapshot = await env.sync.sync_candidate(record_id)
        assert snapshot is not None and snapshot.eligible is False

    stored = await env.db.get(CandidateSnapshot, unconfirmed)
    assert stored is not None and stored.facts == {} and stored.facts_version_id is None


async def test_contact_details_are_not_stored(env: Env) -> None:
    record_id = env.add_candidate(
        facts={"email": "dana.cv@example.com", "reach_me": "+972501234567", "skill_1": "Python"}
    )

    snapshot = await env.sync.sync_candidate(record_id)

    assert snapshot is not None and snapshot.facts == {"skill_1": "Python"}
    row: str = (
        await env.db.execute(
            text(
                "SELECT facts::text || profile::text || search_text || search_tsv::text "
                "FROM candidate_snapshot WHERE record_id = :id"
            ),
            {"id": record_id},
        )
    ).scalar_one()
    assert "@example" not in row and "972501234567" not in row


async def test_a_new_facts_version_marks_results_and_guidance_stale(env: Env) -> None:
    record_id = env.add_candidate()
    other = env.add_candidate()
    await env.sync.sync_candidate(record_id)
    await env.sync.sync_candidate(other)
    result = await env.result(record_id, "job-1")
    guidance = await env.guidance(record_id, None)
    untouched = await env.result(other, "job-1")

    # Re-syncing without a change leaves everything current (7.7).
    await env.sync.sync_candidate(record_id)
    assert not await env.stale(result) and not await env.stale(guidance)

    env.world.records[record_id] = env.world.records[record_id].model_copy(
        update={"facts_version_id": "facts-v2"}
    )
    await env.sync.sync_candidate(record_id)

    assert await env.stale(result) and await env.stale(guidance)
    assert not await env.stale(untouched)


async def test_a_changed_notes_fingerprint_marks_results_stale(env: Env) -> None:
    """6.4: a note added, edited or withdrawn makes the results that used it Stale."""
    record_id = env.add_candidate()
    env.note(record_id, "Strong in Go.")
    await env.sync.sync_candidate(record_id)
    result = await env.result(record_id, "job-1")

    # The note is withdrawn from the AI-usable set (moved to human-only at the owner).
    env.world.human_only[record_id] = [n.text for n in env.world.ai_usable.pop(record_id)]
    snapshot = await env.sync.sync_candidate(record_id)

    assert snapshot is not None and snapshot.notes_fingerprint == "none"
    assert "Strong in Go" not in snapshot.search_text
    assert await env.stale(result)


async def test_becoming_ineligible_marks_results_stale(env: Env) -> None:
    record_id = env.add_candidate()
    await env.sync.sync_candidate(record_id)
    result = await env.result(record_id, "job-1")

    env.world.records[record_id] = _profile(record_id=record_id, lifecycle_state="Declined")
    snapshot = await env.sync.sync_candidate(record_id)

    assert snapshot is not None and snapshot.eligible is False
    assert await env.stale(result)


async def test_a_record_the_owner_no_longer_returns_is_forgotten(env: Env) -> None:
    """An erased or replaced record: its snapshot and results must not linger."""
    record_id = env.add_candidate()
    kept = env.add_candidate()
    await env.sync.sync_candidate(record_id)
    await env.sync.sync_candidate(kept)
    await env.result(record_id, "job-1")
    await env.guidance(record_id, None)
    kept_result = await env.result(kept, "job-1")

    del env.world.records[record_id]
    assert await env.sync.sync_candidate(record_id) is None

    assert await env.db.get(CandidateSnapshot, record_id) is None
    for model in (MatchResult, CvGuidance):
        left = await env.db.scalar(
            select(func.count()).select_from(model).where(model.record_id == record_id)
        )
        assert left == 0
    assert await env.db.get(CandidateSnapshot, kept) is not None
    assert not await env.stale(kept_result)
    # Unknown from the start: nothing to do, no error.
    assert await env.sync.sync_candidate("rec-never-existed") is None


async def test_sync_candidates_pages_through_everything(env: Env) -> None:
    ids = [env.add_candidate() for _ in range(5)]

    count = await env.sync.sync_candidates(since=None)

    assert count == 5
    assert [cursor for _, cursor in env.world.profiles.list_calls] == [None, "2", "4"]
    stored = await env.db.scalars(
        select(CandidateSnapshot.record_id).where(CandidateSnapshot.record_id.in_(ids))
    )
    assert sorted(stored.all()) == sorted(ids)


async def test_sync_candidates_since_only_refreshes_what_changed(env: Env) -> None:
    old = env.add_candidate()
    env.world.records[old] = env.world.records[old].model_copy(
        update={"updated_at": NOW - timedelta(days=3)}
    )
    recent = env.add_candidate()
    env.world.records[recent] = env.world.records[recent].model_copy(update={"updated_at": NOW})

    count = await env.sync.sync_candidates(since=NOW - timedelta(hours=1))

    assert count == 1
    assert await env.db.get(CandidateSnapshot, recent) is not None
    assert await env.db.get(CandidateSnapshot, old) is None


async def test_a_failing_owner_leaves_the_previous_snapshot_untouched(env: Env) -> None:
    record_id = env.add_candidate()
    before = await env.sync.sync_candidate(record_id)
    assert before is not None
    synced_at = before.synced_at

    async def unavailable(_: str) -> None:
        raise CandidateServiceUnavailableError("candidate-service request failed")

    env.world.profiles.get_profile = unavailable  # type: ignore[assignment,method-assign]
    with pytest.raises(CandidateServiceUnavailableError):
        await env.sync.sync_candidate(record_id)

    after = await env.db.get(CandidateSnapshot, record_id)
    assert after is not None and after.synced_at == synced_at and after.eligible is True


# --- jobs ------------------------------------------------------------------------


async def test_sync_job_stores_canonical_skills_and_an_embedding(env: Env) -> None:
    job_id = env.add_job()

    snapshot = await env.sync.sync_job(job_id)

    assert snapshot is not None
    assert (snapshot.version, snapshot.status, snapshot.title) == (3, "Open", "Backend Engineer")
    assert snapshot.required_skills == ["python", "kubernetes", "salesforce"]
    assert snapshot.nice_to_have_skills == ["docker", "kafka"]
    assert len(list(snapshot.embedding)) == 1024
    assert env.embeddings.ids == [{"record_id": None, "job_id": job_id}]


async def test_a_new_job_version_marks_its_results_stale(env: Env) -> None:
    job_id = env.add_job()
    other_job = env.add_job()
    await env.sync.sync_job(job_id)
    result = await env.result("rec-a", job_id)
    job_guidance = await env.guidance("rec-a", job_id)
    general_guidance = await env.guidance("rec-a", None)
    other = await env.result("rec-a", other_job)

    await env.sync.sync_job(job_id)  # nothing changed
    assert not await env.stale(result)

    env.jobs.jobs[job_id] = _job(job_id=job_id, version=4, required_skills=["go"])
    snapshot = await env.sync.sync_job(job_id)

    assert snapshot is not None and snapshot.version == 4 and snapshot.required_skills == ["go"]
    assert await env.stale(result) and await env.stale(job_guidance)
    assert not await env.stale(general_guidance) and not await env.stale(other)


async def test_a_job_that_is_no_longer_open_is_kept_and_its_results_go_stale(env: Env) -> None:
    """1.10: no new results for it; the existing ones are served marked Stale."""
    job_id = env.add_job()
    await env.sync.sync_job(job_id)
    result = await env.result("rec-a", job_id)

    env.jobs.jobs[job_id] = _job(job_id=job_id, status="Paused")
    paused = await env.sync.sync_job(job_id)

    assert paused is not None and paused.status == "Paused"
    assert await env.stale(result)


async def test_a_job_the_source_no_longer_has_is_closed(env: Env) -> None:
    job_id = env.add_job()
    await env.sync.sync_job(job_id)
    result = await env.result("rec-a", job_id)

    del env.jobs.jobs[job_id]
    assert await env.sync.sync_job(job_id) is None

    stored = await env.db.get(JobSnapshot, job_id)
    assert stored is not None and stored.status == "Closed"
    assert await env.stale(result)
    assert await env.sync.sync_job("job-never-existed") is None


async def test_full_job_sync_pages_and_closes_what_the_source_stopped_listing(env: Env) -> None:
    open_ids = [env.add_job() for _ in range(3)]
    gone = env.add_job()
    await env.sync.sync_jobs(updated_since=None)
    assert (await env.db.get(JobSnapshot, gone)) is not None

    del env.jobs.jobs[gone]
    env.jobs.jobs[open_ids[0]] = _job(job_id=open_ids[0], status="Closed")
    count = await env.sync.sync_jobs(updated_since=None)

    assert count == 2  # the two still listed as open
    statuses = {
        job_id: (await env.db.get(JobSnapshot, job_id)).status  # type: ignore[union-attr]
        for job_id in (*open_ids, gone)
    }
    assert statuses == {
        open_ids[0]: "Closed",
        open_ids[1]: "Open",
        open_ids[2]: "Open",
        gone: "Closed",
    }


async def test_incremental_job_sync_does_not_close_anything(env: Env) -> None:
    job_id = env.add_job(updated_at=NOW - timedelta(days=5))
    await env.sync.sync_jobs(updated_since=None)

    count = await env.sync.sync_jobs(updated_since=NOW)

    assert count == 0
    stored = await env.db.get(JobSnapshot, job_id)
    assert stored is not None and stored.status == "Open"


async def test_mark_stale_returns_how_many_rows_changed(env: Env) -> None:
    await env.result("rec-x", "job-1")
    await env.result("rec-x", "job-2", stale=True)
    await env.guidance("rec-x", None)

    assert await env.sync.mark_stale_for_candidate("rec-x") == 2
    assert await env.sync.mark_stale_for_candidate("rec-x") == 0
    assert await env.sync.mark_stale_for_job("job-none") == 0


# --- job-alerts 2.4: the Alert_Setting defaults to on (4.6) ------------------------


async def _alert_setting(env: Env) -> bool | None:
    from app.models import JobAlertSetting

    row = await env.db.scalar(
        select(JobAlertSetting.enabled).where(JobAlertSetting.account_identifier == "acc-1")
    )
    return row


async def test_a_newly_eligible_candidate_gets_alerts_on(env: Env) -> None:
    record_id = env.add_candidate()
    await env.sync.sync_candidate(record_id)
    assert await _alert_setting(env) is True


@pytest.mark.parametrize(
    "profile",
    [
        {"lifecycle_state": "Under_Review"},
        {"lifecycle_state": "One_on_One_Scheduled"},
        {"lifecycle_state": "Placed"},
        {"lifecycle_state": "Declined"},
        {"facts": None},
    ],
)
async def test_a_candidate_who_is_not_eligible_gets_no_setting(
    env: Env, profile: dict[str, Any]
) -> None:
    record_id = env.add_candidate(**profile)
    await env.sync.sync_candidate(record_id)
    assert await _alert_setting(env) is None


async def test_a_resync_never_turns_a_chosen_setting_back_on(env: Env) -> None:
    from app.models import JobAlertSetting

    record_id = env.add_candidate()
    await env.sync.sync_candidate(record_id)
    row = await env.db.get(JobAlertSetting, "acc-1")
    assert row is not None
    row.enabled = False
    await env.db.commit()

    await env.sync.sync_candidate(record_id)
    assert await _alert_setting(env) is False
