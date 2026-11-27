"""SkillInsightService against Postgres (skill-gap-insights task 3.3).

Real Jobs and Candidates go through the snapshot sync and the real scorer, so the
Gaps read here are the ones the matches page shows. Each test is rolled back.
"""

from typing import Any

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import BandThresholds
from app.models import Band, JobSnapshot, MatchResult
from app.schemas.insights import NotApprovedOut, NotConfirmedOut, SkillInsightsSelf
from app.schemas.matching import self_checked
from app.services.insights.band_lift import band_rises, lifted_band, requirement_counts
from app.services.insights.candidate import NotApproved, SkillInsightService, SkillInsightsView
from app.services.insights.course_links import CourseLinkService
from app.services.matching import NotConfirmed
from app.services.session import Role, Session
from tests.conftest import requires_db
from tests.services.test_matching_service import Env as MatchEnv
from tests.services.test_snapshot_values import _job

pytestmark = [pytest.mark.integration, requires_db]

BANDS = BandThresholds(recommended_min=70, possible_min=50)
ADMIN = Session(account_identifier="acc-admin-1", role=Role.HL_ADMIN)
URL = "https://hasoub.example.org/courses/go"

# The default test profile shows python, kubernetes, docker, sql and fastapi.
JOB_A = {"required_skills": ["python", "go"], "nice_to_have_skills": ["java"]}
JOB_B = {"required_skills": ["go", "java"], "nice_to_have_skills": []}
JOB_C = {"required_skills": ["sql", "aws"], "nice_to_have_skills": ["go"]}
CLOSED = {"required_skills": ["react"], "nice_to_have_skills": ["typescript"]}
SHOWN = {"python", "kubernetes", "docker", "sql", "fastapi"}


class Env(MatchEnv):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db)
        self.links = CourseLinkService(db)
        self.insights = SkillInsightService(db, BANDS, self.links)

    async def scored(
        self, account: str, *jobs: dict[str, Any], **candidate: Any
    ) -> tuple[str, list[str]]:
        """A Candidate with this account and their stored results for these Jobs."""
        record_id = await self.candidate(account=account, **candidate)
        job_ids = []
        for job in jobs:
            job_id = await self.job(**job)
            await self.service.compute(record_id=record_id, job_id=job_id)
            job_ids.append(job_id)
        return record_id, job_ids

    async def view(self, account: str, language: Any = "en") -> Any:
        return await self.insights.for_self(
            session=Session(account_identifier=account, role=Role.CANDIDATE), language=language
        )

    async def ok(self, account: str, language: Any = "en") -> SkillInsightsView:
        view = await self.view(account, language)
        assert isinstance(view, SkillInsightsView)
        return view

    async def close(self, job_id: str, job: dict[str, Any]) -> None:
        self.jobs.jobs[job_id] = _job(job_id=job_id, status="Closed", **job)
        await self.sync.sync_job(job_id)

    async def results(self, record_id: str) -> dict[str, MatchResult]:
        rows = await self.db.scalars(select(MatchResult).where(MatchResult.record_id == record_id))
        return {row.job_id: row for row in rows.all()}


@pytest.fixture
def env(db_session: AsyncSession) -> Env:
    return Env(db_session)


# --- counts, ordering and Job lists (1.1 to 1.4, 3.1, 6.4) -------------------------


async def test_gaps_are_counted_and_ordered_and_a_closed_job_drops_out(env: Env) -> None:
    _, (a, b, c, closed) = await env.scored("acc-dana", JOB_A, JOB_B, JOB_C, CLOSED)
    before = await env.ok("acc-dana")
    assert "react" in {gap.skill for gap in before.skills}

    await env.close(closed, CLOSED)
    view = await env.ok("acc-dana")

    # go: required in A and B, nice in C; java: required in B, nice in A; aws: required in C.
    assert [(g.skill, g.required_jobs, g.nice_to_have_jobs) for g in view.skills] == [
        ("go", 2, 1),
        ("java", 1, 1),
        ("aws", 1, 0),
    ]
    go = view.skills[0]
    assert {lift.job.job_id for lift in go.jobs} == {a, b, c}
    assert [lift.severity for lift in go.jobs] == ["required", "required", "nice_to_have"]
    assert go.jobs[-1].job.job_id == c
    # The closed Job leaves every count and list (6.4).
    assert view.open_jobs == 3 and before.open_jobs == 4
    assert closed not in {lift.job.job_id for gap in view.skills for lift in gap.jobs}
    assert {"react", "typescript"}.isdisjoint(gap.skill for gap in view.skills)
    # Only stored Gaps: nothing the Candidate shows is listed (3.1).
    assert SHOWN.isdisjoint(gap.skill for gap in view.skills)


async def test_each_job_shows_the_stored_score_and_band_and_the_lifted_band(env: Env) -> None:
    record_id, job_ids = await env.scored("acc-dana", JOB_A, JOB_B, JOB_C)
    results = await env.results(record_id)
    jobs = {job_id: await env.db.get(JobSnapshot, job_id) for job_id in job_ids}

    view = await env.ok("acc-dana")

    for gap in view.skills:
        rises = 0
        for lift in gap.jobs:
            result, job = results[lift.job.job_id], jobs[lift.job.job_id]
            assert job is not None
            assert (lift.score, lift.band) == (result.score, result.band)
            assert lift.job.title == job.title and lift.job.status == "Open"
            expected = lifted_band(result.components, lift.severity, requirement_counts(job), BANDS)
            assert expected is not None and lift.band_if_shown is expected
            rises += band_rises(lift.band, expected)
        assert gap.band_lift == rises


async def test_the_view_tells_when_it_was_computed_and_a_stale_row_marks_it_updating(
    env: Env,
) -> None:
    record_id, _ = await env.scored("acc-dana", JOB_A, JOB_B)
    newest = max(result.computed_at for result in (await env.results(record_id)).values())

    fresh = await env.ok("acc-dana")
    assert (fresh.computed_at, fresh.updating) == (newest, False)

    await env.db.execute(
        update(MatchResult).where(MatchResult.record_id == record_id).values(stale=True)
    )
    stale = await env.ok("acc-dana")

    # Still shown, labelled as being updated (6.3).
    assert stale.updating is True
    assert [gap.skill for gap in stale.skills] == [gap.skill for gap in fresh.skills]


async def test_course_links_are_attached_to_their_skill_from_the_next_read(env: Env) -> None:
    await env.scored("acc-dana", JOB_A, JOB_B)
    assert all(gap.course_links == [] for gap in (await env.ok("acc-dana")).skills)

    link = await env.links.create(session=ADMIN, skill="go", title="Go in practice", url=URL)
    view = await env.ok("acc-dana")

    links = {gap.skill: [row.id for row in gap.course_links] for gap in view.skills}
    assert links == {"go": [link.id], "java": []}

    await env.links.remove(session=ADMIN, link_id=link.id)
    assert all(gap.course_links == [] for gap in (await env.ok("acc-dana")).skills)


async def test_labels_follow_the_request_language(env: Env) -> None:
    await env.scored("acc-dana", {"required_skills": ["machine learning"]})

    labels = {
        language: (await env.ok("acc-dana", language)).skills[0].label
        for language in ("en", "ar", "he")
    }

    assert labels["ar"] == "تعلم الآلة" and labels["he"] == "למידת מכונה"
    assert labels["en"].casefold() == "machine learning"


# --- not approved, no CV, no Gaps (1.5 to 1.7) -------------------------------------


async def test_a_candidate_who_is_not_approved_sees_no_gaps(env: Env) -> None:
    record_id, _ = await env.scored("acc-dana", JOB_A)
    assert (await env.results(record_id)) != {}

    profile = env.world.records[record_id]
    env.world.records[record_id] = profile.model_copy(update={"lifecycle_state": "Under_Review"})
    await env.sync.sync_candidate(record_id)

    view = await env.view("acc-dana")
    assert view == NotApproved()
    assert NotApprovedOut.model_validate(view).model_dump() == {"status": "not_approved"}


async def test_without_a_confirmed_cv_or_any_snapshot_the_candidate_is_sent_to_the_cv(
    env: Env,
) -> None:
    await env.scored("acc-nocv", JOB_A, facts=None)

    for account in ("acc-nocv", "acc-never-synced"):
        view = await env.view(account)
        assert view == NotConfirmed()
        assert NotConfirmedOut.model_validate(view).model_dump() == {"status": "cv_not_confirmed"}


async def test_no_gap_gives_an_empty_list_with_the_job_count(env: Env) -> None:
    await env.scored("acc-dana", {"required_skills": ["python", "sql"], "nice_to_have_skills": []})

    view = await env.ok("acc-dana")

    assert (view.skills, view.open_jobs) == ([], 1)
    assert SkillInsightsSelf.model_validate(view).model_dump(mode="json")["skills"] == []


# --- two Candidates never meet (1.8, 6.6) -------------------------------------------


async def test_two_candidates_payloads_never_mention_each_other(env: Env) -> None:
    dana, _ = await env.scored("acc-dana", JOB_A, JOB_B)
    alone = self_checked(SkillInsightsSelf.model_validate(await env.ok("acc-dana")))

    # A second Candidate who knows go and java, scored against the same kind of Jobs.
    omar, _ = await env.scored(
        "acc-omar", JOB_A, JOB_B, key_skills=["Go", "Java", "Python"], summary="Builds Go services."
    )
    dana_view = self_checked(SkillInsightsSelf.model_validate(await env.ok("acc-dana")))
    omar_view = self_checked(SkillInsightsSelf.model_validate(await env.ok("acc-omar")))

    dana_text = dana_view.model_dump_json()
    omar_text = omar_view.model_dump_json()
    for text, other_record, other_account in (
        (dana_text, omar, "acc-omar"),
        (omar_text, dana, "acc-dana"),
    ):
        assert other_record not in text and other_account not in text
    # Another Candidate's existence changes nothing in Dana's own counts or Bands.
    assert [
        (g.skill, g.required_jobs, g.nice_to_have_jobs, g.band_lift) for g in dana_view.skills
    ] == [(g.skill, g.required_jobs, g.nice_to_have_jobs, g.band_lift) for g in alone.skills]
    assert dana_view.open_jobs == alone.open_jobs == 2
    assert {"go", "java"}.isdisjoint(gap.skill for gap in omar_view.skills)
    assert all(lift.band in set(Band) for gap in dana_view.skills for lift in gap.jobs)
