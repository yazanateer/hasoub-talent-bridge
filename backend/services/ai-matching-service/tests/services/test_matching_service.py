"""MatchService against a real database (rolled back per test) with fake peers."""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.notes import AiUsableNote
from app.core.config import BandThresholds
from app.models import Band, CandidateSnapshot, JobSnapshot, MatchResult, MatchTaskKind
from app.schemas.matching import MatchAdmin, MatchSelf, is_self_safe
from app.services.assistant.topics import Topic
from app.services.errors import Forbidden, NotFound
from app.services.invocations import LoggedModelClient
from app.services.job_drafts import JobFieldDraft
from app.services.matching import (
    MatchAdminView,
    MatchSelfView,
    MatchService,
    NotConfirmed,
    SnapshotOutOfDate,
)
from app.services.model_client import (
    LANGUAGES,
    AnswerDraft,
    AnswerFact,
    AnswerHelp,
    ExplanationDraft,
    ExtractedFieldDraft,
    GuidanceDraft,
    JobRef,
    Lang,
    ProfileFacts,
    QueryIntent,
    RouteDraft,
    StubModelClient,
)
from app.services.scorer import Gap, ScoreBreakdown
from app.services.session import Role, Session
from app.services.snapshot import SnapshotSync
from tests.conftest import requires_db
from tests.fakes import FakeCandidateWorld, FakeJobs, RecordingEmbeddings
from tests.services.test_snapshot_values import _job, _profile

pytestmark = [pytest.mark.integration, requires_db]

NOW = datetime(2026, 11, 13, 12, 0, tzinfo=UTC)
ADMIN = Session(account_identifier="acc-admin", role=Role.HL_ADMIN)


class CountingModel:
    """The stub, counting every call; ``fail`` makes explain raise."""

    def __init__(self) -> None:
        self._stub = StubModelClient()
        self.calls = 0
        self.fail = False

    async def extract(self, *, raw_text: str) -> list[ExtractedFieldDraft]:
        self.calls += 1
        return await self._stub.extract(raw_text=raw_text)

    async def extract_job(
        self, *, title: str, location_text: str, source_content: str
    ) -> list[JobFieldDraft]:
        self.calls += 1
        return await self._stub.extract_job(
            title=title, location_text=location_text, source_content=source_content
        )

    async def explain(self, *, breakdown: ScoreBreakdown, language: Lang) -> ExplanationDraft:
        self.calls += 1
        if self.fail:
            raise RuntimeError("provider down")
        return await self._stub.explain(breakdown=breakdown, language=language)

    async def guide(
        self, *, profile: ProfileFacts, gaps: Sequence[Gap], language: Lang
    ) -> list[GuidanceDraft]:
        self.calls += 1
        return await self._stub.guide(profile=profile, gaps=gaps, language=language)

    async def parse_query(self, *, query: str, jobs: Sequence[JobRef] = ()) -> QueryIntent:
        self.calls += 1
        return await self._stub.parse_query(query=query, jobs=jobs)

    async def route_question(
        self, *, question: str, role: Role, topics: Sequence[Topic], language: Lang
    ) -> RouteDraft:
        self.calls += 1
        return await self._stub.route_question(
            question=question, role=role, topics=topics, language=language
        )

    async def answer(
        self,
        *,
        question: str,
        language: Lang,
        facts: Sequence[AnswerFact],
        help: Sequence[AnswerHelp],
    ) -> AnswerDraft:
        self.calls += 1
        return await self._stub.answer(question=question, language=language, facts=facts, help=help)


class _NullSink:
    async def record(self, **_: Any) -> None:
        return None


class RecordingTasks:
    def __init__(self) -> None:
        self.enqueued: list[tuple[MatchTaskKind, str | None, str | None]] = []

    async def enqueue(
        self, *, kind: MatchTaskKind, record_id: str | None, job_id: str | None
    ) -> None:
        self.enqueued.append((kind, record_id, job_id))


class Env:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.world = FakeCandidateWorld()
        self.jobs = FakeJobs()
        self.model = CountingModel()
        self.tasks = RecordingTasks()
        self.now = NOW
        self.sync = SnapshotSync(
            db,
            profiles=self.world.profiles,
            notes=self.world.notes,
            jobs=self.jobs,
            embeddings=RecordingEmbeddings(),
            clock=self._tick,
        )
        self.service = MatchService(
            db,
            model=LoggedModelClient(self.model, _NullSink()),
            notes=self.world.notes,
            bands=BandThresholds(recommended_min=70, possible_min=50),
            tasks=self.tasks,
            clock=self._tick,
        )

    def _tick(self) -> datetime:
        self.now += timedelta(seconds=1)
        return self.now

    async def candidate(self, *, account: str | None = None, **kwargs: Any) -> str:
        record_id = f"rec-{uuid.uuid4()}"
        profile = _profile(record_id=record_id, **kwargs)
        if account is not None:
            profile = profile.model_copy(update={"account_identifier": account})
        self.world.records[record_id] = profile
        await self.sync.sync_candidate(record_id)
        return record_id

    async def job(self, **kwargs: Any) -> str:
        job_id = f"job-{uuid.uuid4()}"
        self.jobs.jobs[job_id] = _job(job_id=job_id, **kwargs)
        await self.sync.sync_job(job_id)
        return job_id

    async def note(self, record_id: str, body: str) -> None:
        notes = self.world.ai_usable.setdefault(record_id, [])
        notes.append(AiUsableNote(note_id=f"note-{len(notes)}", text=body, updated_at=self.now))
        await self.sync.sync_candidate(record_id)

    async def rows(self, record_id: str) -> int:
        return int(
            await self.db.scalar(
                select(func.count())
                .select_from(MatchResult)
                .where(MatchResult.record_id == record_id)
            )
            or 0
        )


@pytest.fixture
def env(db_session: AsyncSession) -> Env:
    return Env(db_session)


def _session(account: str) -> Session:
    return Session(account_identifier=account, role=Role.CANDIDATE)


# The default profile lists python and k8s, shows fastapi in its summary, docker
# as a listed fact and sql in an education project.
STRONG_JOB = {"required_skills": ["sql", "fastapi"], "nice_to_have_skills": ["docker"]}
WEAK_JOB = {"required_skills": ["go", "rust", "kafka"], "nice_to_have_skills": []}
MID_JOB = {"required_skills": ["sql", "python", "go"], "nice_to_have_skills": []}


# --- compute ---------------------------------------------------------------------


async def test_compute_persists_one_row_per_pair_with_its_input_identifiers(env: Env) -> None:
    record_id = await env.candidate()
    job_id = await env.job(**STRONG_JOB)

    result = await env.service.compute(record_id=record_id, job_id=job_id)

    assert result is not None and await env.rows(record_id) == 1
    assert 0 <= result.score <= 100 and result.band is Band.RECOMMENDED
    assert (result.facts_version_id, result.job_version, result.notes_fingerprint) == (
        "facts-v1",
        3,
        "none",
    )
    assert result.stale is False and result.failure_count == 0 and result.computed_at > NOW
    assert set(result.components) == {"required", "nice_to_have", "semantic", "evidence"}
    stored = result.explanation
    assert set(stored["reasons"]) == {"en", "ar", "he"} and all(stored["reasons"].values())
    assert [s["requirement"] for s in stored["strengths"]] == ["sql", "fastapi"]
    assert stored["self"]["strengths"] == stored["strengths"]  # no notes: the same lists


async def test_compute_does_not_recompute_when_the_inputs_are_unchanged(env: Env) -> None:
    """7.7: one computation per change of inputs."""
    record_id = await env.candidate()
    job_id = await env.job(**STRONG_JOB)
    first = await env.service.compute(record_id=record_id, job_id=job_id)
    calls = env.model.calls
    assert first is not None

    again = await env.service.compute(record_id=record_id, job_id=job_id)

    assert again is not None and again.computed_at == first.computed_at
    assert env.model.calls == calls and await env.rows(record_id) == 1


async def test_compute_runs_again_after_an_input_changed(env: Env) -> None:
    record_id = await env.candidate()
    job_id = await env.job(**MID_JOB)
    first = await env.service.compute(record_id=record_id, job_id=job_id)
    assert first is not None
    first_score, first_computed = first.score, first.computed_at

    env.jobs.jobs[job_id] = _job(job_id=job_id, version=4, required_skills=["sql"])
    await env.sync.sync_job(job_id)  # marks the result Stale
    second = await env.service.compute(record_id=record_id, job_id=job_id)

    assert second is not None and await env.rows(record_id) == 1
    assert second.job_version == 4 and second.stale is False
    assert second.computed_at > first_computed and second.score > first_score


@pytest.mark.parametrize(
    "candidate_kwargs",
    [{"facts": None}, {"lifecycle_state": "Declined"}],
)
async def test_nothing_is_scored_for_an_ineligible_candidate(
    env: Env, candidate_kwargs: dict[str, Any]
) -> None:
    """1.9, 4.3: no confirmed facts, or Declined: no Suitability_Score."""
    record_id = await env.candidate(**candidate_kwargs)
    job_id = await env.job(**STRONG_JOB)

    assert await env.service.compute(record_id=record_id, job_id=job_id) is None
    assert await env.rows(record_id) == 0 and env.model.calls == 0


async def test_nothing_new_is_scored_for_a_job_that_is_not_open(env: Env) -> None:
    record_id = await env.candidate()
    job_id = await env.job(status="Paused", **STRONG_JOB)

    assert await env.service.compute(record_id=record_id, job_id=job_id) is None
    assert await env.service.compute(record_id=record_id, job_id="job-unknown") is None
    assert await env.service.compute(record_id="rec-unknown", job_id=job_id) is None
    assert await env.rows(record_id) == 0


async def test_compute_refuses_notes_newer_than_the_snapshot(env: Env) -> None:
    record_id = await env.candidate()
    job_id = await env.job(**STRONG_JOB)
    # A note appears at the owner; the snapshot has not been synced since.
    env.world.ai_usable[record_id] = [AiUsableNote(note_id="n", text="Knows Go.", updated_at=NOW)]

    with pytest.raises(SnapshotOutOfDate):
        await env.service.compute(record_id=record_id, job_id=job_id)

    assert await env.rows(record_id) == 0


async def test_a_failed_computation_keeps_the_last_good_result_stale(env: Env) -> None:
    """7.6: the result stays, labelled, and the failure is counted."""
    record_id = await env.candidate()
    job_id = await env.job(**MID_JOB)
    good = await env.service.compute(record_id=record_id, job_id=job_id)
    assert good is not None
    good_score = good.score
    env.jobs.jobs[job_id] = _job(job_id=job_id, version=4, required_skills=["sql"])
    await env.sync.sync_job(job_id)
    env.model.fail = True

    with pytest.raises(RuntimeError):
        await env.service.compute(record_id=record_id, job_id=job_id)
    await env.db.rollback()
    marked = await env.service.mark_failed(record_id=record_id, job_id=job_id)

    row = await env.db.scalar(
        select(MatchResult)
        .where(MatchResult.record_id == record_id)
        .execution_options(populate_existing=True)
    )
    assert marked == 1 and row is not None
    assert (row.score, row.stale, row.failure_count, row.job_version) == (good_score, True, 1, 3)


# --- notes: used for the score, cited only to an admin (6.3) ----------------------


async def test_a_note_raises_the_score_and_is_cited_to_the_admin_only(env: Env) -> None:
    account = f"acc-{uuid.uuid4()}"
    record_id = await env.candidate(account=account)
    job_id = await env.job(required_skills=["sql", "terraform"], nice_to_have_skills=[])
    before = await env.service.compute(record_id=record_id, job_id=job_id)
    assert before is not None
    score_before = before.score

    await env.note(record_id, "Showed Terraform at the hackathon; calm under pressure.")
    after = await env.service.compute(record_id=record_id, job_id=job_id)

    assert after is not None and after.score > score_before
    [ranked] = await env.service.ranking(session=ADMIN, job_id=job_id)
    admin = MatchAdmin.model_validate(ranked).model_dump(mode="json")
    cited = [
        s["evidence"] for s in admin["explanation"]["strengths"] if s["requirement"] == "terraform"
    ]
    assert cited and cited[0]["kind"] == "note" and "hackathon" in cited[0]["snippet"]

    own = await env.service.get_self(session=_session(account), job_id=job_id)
    assert isinstance(own, MatchSelfView)
    payload = MatchSelf.model_validate(own).model_dump(mode="json")
    assert is_self_safe(payload)
    assert "hackathon" not in str(payload) and "calm under pressure" not in str(payload)
    # Same score and band; the skill only the note shows is a Gap in the candidate's view.
    assert (payload["score"], payload["band"]) == (admin["score"], admin["band"])
    assert {"requirement": "terraform", "severity": "required"} in payload["explanation"]["gaps"]
    assert "terraform" not in [s["requirement"] for s in payload["explanation"]["strengths"]]


# --- Candidate reads --------------------------------------------------------------


async def test_list_self_returns_own_open_job_scores_best_first(env: Env) -> None:
    account = f"acc-{uuid.uuid4()}"
    record_id = await env.candidate(account=account)
    strong = await env.job(title="Strong", **STRONG_JOB)
    weak = await env.job(title="Weak", **WEAK_JOB)
    closed = await env.job(title="Closed", **STRONG_JOB)
    for job_id in (strong, weak, closed):
        await env.service.compute(record_id=record_id, job_id=job_id)
    env.jobs.jobs[closed] = _job(job_id=closed, status="Closed", **STRONG_JOB)
    await env.sync.sync_job(closed)

    views = await env.service.list_self(session=_session(account), language="he")

    assert isinstance(views, list)
    assert [view.job.title for view in views] == ["Strong", "Weak"]
    assert views[0].score > views[1].score
    assert views[0].band is Band.RECOMMENDED and views[1].band is Band.STRETCH
    assert views[0].explanation["reason"].startswith("מומלץ")
    assert all(is_self_safe(MatchSelf.model_validate(v).model_dump(mode="json")) for v in views)


async def test_a_candidate_without_confirmed_facts_is_told_so(env: Env) -> None:
    account = f"acc-{uuid.uuid4()}"
    await env.candidate(account=account, facts=None)
    job_id = await env.job(**STRONG_JOB)

    assert await env.service.list_self(session=_session(account)) == NotConfirmed()
    assert await env.service.get_self(session=_session(account), job_id=job_id) == NotConfirmed()
    # An account that has no snapshot at all is in the same position.
    assert await env.service.list_self(session=_session("acc-nobody")) == NotConfirmed()


@pytest.mark.parametrize("state", ["Registered", "Under_Review", "One_on_One_Scheduled"])
async def test_scores_are_shown_before_approval_once_the_cv_is_confirmed(
    env: Env, state: str
) -> None:
    """3.8 as amended by public-job-board 3.9."""
    account = f"acc-{uuid.uuid4()}"
    record_id = await env.candidate(account=account, lifecycle_state=state)
    job_id = await env.job(**STRONG_JOB)
    await env.service.compute(record_id=record_id, job_id=job_id)

    views = await env.service.list_self(session=_session(account))
    assert isinstance(views, list) and [v.job.job_id for v in views] == [job_id]
    view = await env.service.get_self(session=_session(account), job_id=job_id)
    assert isinstance(view, MatchSelfView) and view.band is Band.RECOMMENDED


@pytest.mark.parametrize("state", ["Placed", "Declined"])
async def test_scores_are_not_exposed_once_placed_or_declined(env: Env, state: str) -> None:
    """3.8"""
    account = f"acc-{uuid.uuid4()}"
    record_id = await env.candidate(account=account, lifecycle_state="Approved_Active")
    job_id = await env.job(**STRONG_JOB)
    await env.service.compute(record_id=record_id, job_id=job_id)
    profile = env.world.records[record_id]
    env.world.records[record_id] = profile.model_copy(update={"lifecycle_state": state})
    await env.sync.sync_candidate(record_id)

    assert await env.service.list_self(session=_session(account)) == []
    with pytest.raises(NotFound):
        await env.service.get_self(session=_session(account), job_id=job_id)


async def test_an_unconfirmed_candidate_before_approval_is_told_so(env: Env) -> None:
    """public-job-board 3.10"""
    account = f"acc-{uuid.uuid4()}"
    await env.candidate(account=account, lifecycle_state="Registered", facts=None)
    job_id = await env.job(**STRONG_JOB)

    assert await env.service.list_self(session=_session(account)) == NotConfirmed()
    assert await env.service.get_self(session=_session(account), job_id=job_id) == NotConfirmed()


async def test_a_candidate_can_only_ever_reach_their_own_results(env: Env) -> None:
    """3.6: another candidate's score is not found, and nothing about them is disclosed."""
    mine = f"acc-{uuid.uuid4()}"
    theirs = f"acc-{uuid.uuid4()}"
    my_record = await env.candidate(account=mine)
    their_record = await env.candidate(account=theirs)
    shared = await env.job(**STRONG_JOB)
    only_theirs = await env.job(**WEAK_JOB)
    await env.service.compute(record_id=my_record, job_id=shared)
    await env.service.compute(record_id=their_record, job_id=shared)
    await env.service.compute(record_id=their_record, job_id=only_theirs)

    views = await env.service.list_self(session=_session(mine))
    assert isinstance(views, list) and [v.job.job_id for v in views] == [shared]
    with pytest.raises(NotFound):
        await env.service.get_self(session=_session(mine), job_id=only_theirs)
    with pytest.raises(NotFound):
        await env.service.get_self(session=_session(mine), job_id="job-unknown")
    assert their_record not in str(views) and theirs not in str(views)


async def test_get_self_for_a_job_that_closed_serves_the_last_result_marked_stale(env: Env) -> None:
    """1.10"""
    account = f"acc-{uuid.uuid4()}"
    record_id = await env.candidate(account=account)
    job_id = await env.job(**STRONG_JOB)
    await env.service.compute(record_id=record_id, job_id=job_id)
    env.jobs.jobs[job_id] = _job(job_id=job_id, status="Closed", **STRONG_JOB)
    await env.sync.sync_job(job_id)

    view = await env.service.get_self(session=_session(account), job_id=job_id)

    assert isinstance(view, MatchSelfView) and view.stale is True and view.job.status == "Closed"


@pytest.mark.parametrize("role", [Role.HL_ADMIN, Role.REFERRER])
async def test_self_reads_are_for_candidates_only(env: Env, role: Role) -> None:
    session = Session(account_identifier="acc-x", role=role)

    with pytest.raises(Forbidden):
        await env.service.list_self(session=session)
    with pytest.raises(Forbidden):
        await env.service.get_self(session=session, job_id="job-1")


# --- HL_Admin reads ---------------------------------------------------------------


async def test_ranking_orders_by_band_then_score_and_filters_by_band(env: Env) -> None:
    job_id = await env.job(**MID_JOB)  # sql, python, go
    strong = await env.candidate(
        full_name="Strong", facts={"experience_1": "SQL, Python and Golang services"}
    )
    middle = await env.candidate(full_name="Middle")  # sql shown, python listed, no go
    weak = await env.candidate(
        full_name="Weak", facts={"skill_1": "Excel"}, key_skills=[], summary=None
    )
    for record_id in (weak, middle, strong):
        await env.service.compute(record_id=record_id, job_id=job_id)

    ranking = await env.service.ranking(session=ADMIN, job_id=job_id)

    assert [view.full_name for view in ranking] == ["Strong", "Middle", "Weak"]
    assert [view.band for view in ranking] == [Band.RECOMMENDED, Band.POSSIBLE_FIT, Band.STRETCH]
    assert [view.score for view in ranking] == sorted((v.score for v in ranking), reverse=True)
    assert all(isinstance(view, MatchAdminView) and view.job is None for view in ranking)
    assert ranking[0].explanation["components"]["required"] == 55.0
    only = await env.service.ranking(session=ADMIN, job_id=job_id, band=Band.POSSIBLE_FIT)
    assert [view.full_name for view in only] == ["Middle"]
    assert await env.service.ranking(session=ADMIN, job_id=job_id, band=Band.RECOMMENDED) == [
        ranking[0]
    ]


async def test_ranking_leaves_out_declined_placed_and_unconfirmed_candidates(env: Env) -> None:
    """4.3"""
    job_id = await env.job(**STRONG_JOB)
    active = await env.candidate(full_name="Active")
    placed = await env.candidate(full_name="Placed")
    declined = await env.candidate(full_name="Declined")
    for record_id in (active, placed, declined):
        await env.service.compute(record_id=record_id, job_id=job_id)
    env.world.records[placed] = _profile(
        record_id=placed, full_name="Placed", lifecycle_state="Placed"
    )
    env.world.records[declined] = _profile(
        record_id=declined, full_name="Declined", lifecycle_state="Declined"
    )
    await env.sync.sync_candidate(placed)
    await env.sync.sync_candidate(declined)

    ranking = await env.service.ranking(session=ADMIN, job_id=job_id)

    assert [view.full_name for view in ranking] == ["Active"]


async def test_ranking_shows_stale_results_as_stale(env: Env) -> None:
    """4.8"""
    record_id = await env.candidate()
    job_id = await env.job(**STRONG_JOB)
    await env.service.compute(record_id=record_id, job_id=job_id)
    env.jobs.jobs[job_id] = _job(job_id=job_id, version=9, **STRONG_JOB)
    await env.sync.sync_job(job_id)

    [view] = await env.service.ranking(session=ADMIN, job_id=job_id)

    assert view.stale is True


async def test_ranking_is_for_admins_and_for_known_jobs(env: Env) -> None:
    job_id = await env.job(**STRONG_JOB)

    for role in (Role.CANDIDATE, Role.REFERRER):
        with pytest.raises(Forbidden):
            await env.service.ranking(
                session=Session(account_identifier="acc-x", role=role), job_id=job_id
            )
    with pytest.raises(NotFound):
        await env.service.ranking(session=ADMIN, job_id="job-unknown")
    assert await env.service.ranking(session=ADMIN, job_id=job_id) == []


async def test_candidate_matches_lists_one_candidates_open_jobs_with_the_job(env: Env) -> None:
    record_id = await env.candidate()
    strong = await env.job(title="Strong", **STRONG_JOB)
    weak = await env.job(title="Weak", **WEAK_JOB)
    for job_id in (weak, strong):
        await env.service.compute(record_id=record_id, job_id=job_id)

    views = await env.service.candidate_matches(session=ADMIN, record_id=record_id)

    assert [view.job.title for view in views if view.job] == ["Strong", "Weak"]
    assert all(view.record_id == record_id for view in views)
    payload = MatchAdmin.model_validate(views[0]).model_dump(mode="json")
    assert payload["job"]["job_id"] == strong and "components" in payload["explanation"]
    with pytest.raises(NotFound):
        await env.service.candidate_matches(session=ADMIN, record_id="rec-unknown")
    with pytest.raises(Forbidden):
        await env.service.candidate_matches(session=_session("acc-x"), record_id=record_id)


async def test_reads_never_invoke_the_model(env: Env) -> None:
    """7.3: every page view is served from stored results."""
    account = f"acc-{uuid.uuid4()}"
    record_id = await env.candidate(account=account)
    job_id = await env.job(**STRONG_JOB)
    await env.service.compute(record_id=record_id, job_id=job_id)
    calls = env.model.calls

    for language in LANGUAGES:
        await env.service.list_self(session=_session(account), language=language)
        await env.service.get_self(session=_session(account), job_id=job_id, language=language)
        await env.service.ranking(session=ADMIN, job_id=job_id, language=language)
        await env.service.candidate_matches(session=ADMIN, record_id=record_id, language=language)

    assert env.model.calls == calls


# --- recompute --------------------------------------------------------------------


async def test_request_recompute_marks_stale_and_schedules_the_work(env: Env) -> None:
    """4.8, 7.5: the stored result keeps being served, labelled, until replaced."""
    first = await env.candidate()
    second = await env.candidate()
    job_id = await env.job(**STRONG_JOB)
    for record_id in (first, second):
        await env.service.compute(record_id=record_id, job_id=job_id)

    one = await env.service.request_recompute(session=ADMIN, job_id=job_id, record_id=first)
    stale_after_one = [v.stale for v in await env.service.ranking(session=ADMIN, job_id=job_id)]
    whole_job = await env.service.request_recompute(session=ADMIN, job_id=job_id)

    assert one == 1 and sorted(stale_after_one) == [False, True]
    assert whole_job == 1  # the other one; the first was already Stale
    assert all(v.stale for v in await env.service.ranking(session=ADMIN, job_id=job_id))
    assert env.tasks.enqueued == [
        (MatchTaskKind.PAIR, first, job_id),
        (MatchTaskKind.JOB_CHANGED, None, job_id),
    ]


async def test_request_recompute_is_for_admins_and_known_jobs(env: Env) -> None:
    job_id = await env.job(**STRONG_JOB)

    with pytest.raises(Forbidden):
        await env.service.request_recompute(session=_session("acc-x"), job_id=job_id)
    with pytest.raises(NotFound):
        await env.service.request_recompute(session=ADMIN, job_id="job-unknown")
    assert env.tasks.enqueued == []


async def test_stored_rows_and_snapshots_are_untouched_by_reads(env: Env) -> None:
    """2.4: scoring and reading never write to a snapshot of the owner's data."""
    record_id = await env.candidate()
    job_id = await env.job(**STRONG_JOB)
    candidate = await env.db.get(CandidateSnapshot, record_id)
    job = await env.db.get(JobSnapshot, job_id)
    assert candidate is not None and job is not None
    before = (dict(candidate.facts), dict(candidate.profile), candidate.synced_at, job.synced_at)

    await env.service.compute(record_id=record_id, job_id=job_id)
    await env.service.ranking(session=ADMIN, job_id=job_id)
    await env.db.refresh(candidate)
    await env.db.refresh(job)

    assert (
        dict(candidate.facts),
        dict(candidate.profile),
        candidate.synced_at,
        job.synced_at,
    ) == before
