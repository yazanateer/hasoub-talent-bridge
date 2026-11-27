"""CommunityStatsService against Postgres (skill-gap-insights task 3.5).

Jobs and Candidates go through the real snapshot sync and scorer, so the counted
Gaps are the ones each Candidate sees. The fixture below is computed by hand.
Each test is rolled back.

Every profile also shows docker and sql (CV facts) and fastapi (summary).
Jobs: J1 requires python, go (nice java); J2 requires go; J3 requires sql, aws
(nice go). Java is only ever nice-to-have, so its required and any-Gap counts
differ. The Gaps per Candidate and Job:

| Candidate | key skills | J1              | J2 | J3             |
|-----------|------------|-----------------|----|----------------|
| C1        | Python, Go | java (nice)     |    | aws            |
| C2        | Python     | go, java (nice) | go | aws, go (nice) |
| C3        | Java       | python, go      | go | aws, go (nice) |
"""

import json
from typing import Any

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    CandidateSnapshot,
    CommunitySkillStat,
    InsightsRun,
    MatchResult,
    MatchTask,
    MatchTaskKind,
    MatchTaskStatus,
)
from app.schemas.insights import CommunityInsightsOut
from app.services.errors import Forbidden
from app.services.insights.community import CommunityCount, CommunityStatsService
from app.services.session import Role, Session
from tests.conftest import requires_db
from tests.services.test_matching_service import Env as MatchEnv
from tests.services.test_snapshot_values import _job

pytestmark = [pytest.mark.integration, requires_db]

ADMIN = Session(account_identifier="acc-admin-1", role=Role.HL_ADMIN)
J1 = {"required_skills": ["python", "go"], "nice_to_have_skills": ["java"]}
J2 = {"required_skills": ["go"], "nice_to_have_skills": []}
J3 = {"required_skills": ["sql", "aws"], "nice_to_have_skills": ["go"]}
CLOSING = {"required_skills": ["react", "go"], "nice_to_have_skills": ["typescript"]}

# (jobs_required, jobs_nice_to_have, candidates_required_gap, candidates_any_gap, have)
EXPECTED = {
    "python": (1, 0, 1, 1, 2),
    "go": (2, 1, 2, 2, 1),
    "java": (0, 1, 0, 2, 1),
    "sql": (1, 0, 0, 0, 3),
    "aws": (1, 0, 3, 3, 0),
}


class Env(MatchEnv):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db)
        self.job_ids: list[str] = []
        self.record_ids: dict[str, str] = {}

    def stats(self, threshold: int = 1) -> CommunityStatsService:
        return CommunityStatsService(self.db, threshold=threshold, clock=self._tick)

    async def jobs_open(self, *jobs: dict[str, Any]) -> list[str]:
        for job in jobs:
            self.job_ids.append(await self.job(**job))
        return self.job_ids

    async def scored(self, account: str, key_skills: list[str], **profile: Any) -> str:
        """A Candidate scored against every Job created so far."""
        record_id = await self.candidate(account=account, key_skills=key_skills, **profile)
        self.record_ids[account] = record_id
        for job_id in self.job_ids:
            await self.service.compute(record_id=record_id, job_id=job_id)
        return record_id

    async def fixture(self) -> None:
        """The three Eligible_Candidates of the module table, against J1 to J3."""
        await self.jobs_open(J1, J2, J3)
        await self.scored("acc-c1", ["Python", "Go"])
        await self.scored("acc-c2", ["Python"])
        await self.scored("acc-c3", ["Java"])

    async def close(self, job_id: str, job: dict[str, Any]) -> None:
        self.jobs.jobs[job_id] = _job(job_id=job_id, status="Closed", **job)
        await self.sync.sync_job(job_id)

    async def stored(self) -> dict[str, tuple[int, int, int, int, int]]:
        rows = await self.db.scalars(select(CommunitySkillStat))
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


@pytest.fixture
def env(db_session: AsyncSession) -> Env:
    return Env(db_session)


# --- counts (4.1, 4.7) ---------------------------------------------------------------


async def test_counts_match_the_hand_computed_fixture(env: Env) -> None:
    await env.fixture()

    run = await env.stats().refresh()

    assert await env.stored() == EXPECTED
    assert (run.open_jobs, run.eligible_candidates) == (3, 3)
    view = await env.stats().read(session=ADMIN)
    assert (view.open_jobs, view.eligible_candidates, view.computed_at) == (
        3,
        3,
        run.computed_at,
    )


async def test_ineligible_and_not_approved_candidates_are_not_counted(env: Env) -> None:
    await env.fixture()
    # Scored like the others, so their Gaps are stored, but none of them may count.
    reviewed = await env.scored("acc-review", ["AWS"])
    await env.db.execute(
        update(CandidateSnapshot)
        .where(CandidateSnapshot.record_id == reviewed)
        .values(lifecycle_state="Under_Review")
    )
    await env.scored("acc-declined", ["AWS"], lifecycle_state="Declined")
    await env.scored("acc-no-cv", ["AWS"], facts=None)
    assert await env.db.scalar(
        select(func.count()).select_from(MatchResult).where(MatchResult.record_id == reviewed)
    )

    run = await env.stats().refresh()

    assert await env.stored() == EXPECTED
    assert run.eligible_candidates == 3


@pytest.mark.parametrize(
    "change", [{"facts_version_id": None}, {"eligible": False}], ids=["no-cv", "not-eligible"]
)
async def test_every_eligibility_condition_counts_on_its_own(
    env: Env, change: dict[str, Any]
) -> None:
    await env.fixture()
    # C1 stays Approved_Active with stored results; only this one condition fails.
    await env.db.execute(
        update(CandidateSnapshot)
        .where(CandidateSnapshot.record_id == env.record_ids["acc-c1"])
        .values(**change)
    )

    run = await env.stats().refresh()

    assert run.eligible_candidates == 2
    stored = await env.stored()
    # C1 had a nice java Gap and a required aws Gap, and showed python and go.
    assert stored["java"][2:] == (0, 1, 1)
    assert stored["aws"][2:] == (2, 2, 0)
    assert stored["python"][4] == 1


async def test_a_closed_job_is_excluded_after_a_refresh(env: Env) -> None:
    (closing,) = await env.jobs_open(CLOSING)
    # C4 is scored against the closing Job only: their go Gap comes from it alone.
    await env.scored("acc-c4", ["Python"])
    await env.fixture()
    service = env.stats()
    await service.refresh()
    assert {"react", "typescript"} <= set(await env.stored())
    assert (await env.stored())["go"][2] == 3

    await env.close(closing, CLOSING)
    run = await service.refresh()

    # C4 shows python and sql like everyone, and nothing else changes.
    assert await env.stored() == {
        **EXPECTED,
        "python": (1, 0, 1, 1, 3),
        "sql": (1, 0, 0, 0, 4),
    }
    assert (run.open_jobs, run.eligible_candidates) == (3, 4)
    view = await service.read(session=ADMIN)
    assert view.open_jobs == 3
    assert {"react", "typescript"}.isdisjoint(skill.skill for skill in view.skills)


async def test_a_refresh_replaces_the_rows_and_the_newest_run_is_read(env: Env) -> None:
    await env.fixture()
    service = env.stats()
    first = await service.refresh()
    await env.jobs_open({"required_skills": ["rust"], "nice_to_have_skills": []})

    second = await service.refresh()

    assert second.computed_at > first.computed_at
    assert await env.db.scalar(select(func.count()).select_from(InsightsRun)) == 2
    assert (await env.stored())["rust"] == (1, 0, 0, 0, 0)
    view = await service.read(session=ADMIN)
    assert (view.computed_at, view.open_jobs) == (second.computed_at, 4)


async def test_unknown_severities_and_skills_no_open_job_asks_for_are_skipped(env: Env) -> None:
    await env.fixture()
    result = await env.db.scalar(
        select(MatchResult).where(MatchResult.record_id == env.record_ids["acc-c1"]).limit(1)
    )
    assert result is not None
    gaps = [
        *result.explanation.get("gaps", []),
        {"requirement": "rust", "severity": "required"},
        {"requirement": "python", "severity": "optional"},
    ]
    await env.db.execute(
        update(MatchResult)
        .where(MatchResult.id == result.id)
        .values(explanation={**result.explanation, "gaps": gaps})
    )

    await env.stats().refresh()

    assert await env.stored() == EXPECTED


# --- hiding and the payload (4.3, 4.4) -----------------------------------------------


async def test_read_hides_counts_below_the_threshold(env: Env) -> None:
    await env.fixture()
    service = env.stats(threshold=3)
    await service.refresh()

    view = await service.read(session=ADMIN)

    by_skill = {skill.skill: skill for skill in view.skills}
    hidden = CommunityCount(value=None, below_threshold=True)
    assert by_skill["aws"].candidates_required_gap == CommunityCount(value=3)
    assert by_skill["go"].candidates_required_gap == hidden
    assert by_skill["python"].candidates_required_gap == hidden
    assert by_skill["sql"].candidates_required_gap == CommunityCount(value=0)
    assert by_skill["sql"].candidates_have == CommunityCount(value=3)
    assert by_skill["python"].candidates_have == hidden
    assert by_skill["java"].candidates_required_gap == CommunityCount(value=0)
    assert by_skill["java"].candidates_any_gap == hidden
    # Exact counts first, then hidden (by Job counts, then token), then 0 (4.2).
    assert [skill.skill for skill in view.skills] == ["aws", "go", "python", "sql", "java"]
    assert view.small_group_threshold == 3
    # The stored counts stay exact; only the way out is hidden.
    assert (await env.stored())["go"][2] == 2


async def test_the_payload_names_no_candidate(env: Env) -> None:
    await env.fixture()
    service = env.stats()
    await service.refresh()

    payload = CommunityInsightsOut.model_validate(
        await service.read(session=ADMIN)
    ).model_dump_json()

    for account, record_id in env.record_ids.items():
        assert account not in payload and record_id not in payload
    assert "Dana Example" not in payload
    assert all(job_id not in payload for job_id in env.job_ids)
    assert json.loads(payload)["eligible_candidates"] == 3


# --- freshness (4.7, 6.3) -------------------------------------------------------------


async def test_before_the_first_refresh_the_view_is_empty(env: Env) -> None:
    await env.fixture()

    view = await env.stats().read(session=ADMIN)

    assert (view.skills, view.open_jobs, view.eligible_candidates, view.computed_at) == (
        [],
        0,
        0,
        None,
    )


@pytest.mark.parametrize(
    ("status", "updating"),
    [
        (MatchTaskStatus.QUEUED, True),
        (MatchTaskStatus.PROCESSING, True),
        (MatchTaskStatus.DONE, False),
        (MatchTaskStatus.FAILED, False),
    ],
)
async def test_updating_while_a_refresh_is_queued_or_running(
    env: Env, status: MatchTaskStatus, updating: bool
) -> None:
    env.db.add(MatchTask(kind=MatchTaskKind.INSIGHTS_REFRESH, status=status, attempts=0))
    # Other kinds pending never mark the community view as updating.
    env.db.add(MatchTask(kind=MatchTaskKind.RECONCILE, status=MatchTaskStatus.QUEUED, attempts=0))
    await env.db.flush()

    view = await env.stats().read(session=ADMIN)

    assert view.updating is updating


# --- jobs for a skill (4.5) and roles (4.6) ------------------------------------------


async def test_jobs_for_a_skill_lists_its_open_jobs(env: Env) -> None:
    (closing,) = await env.jobs_open({"required_skills": ["go"], "nice_to_have_skills": []})
    await env.fixture()
    j1, j2, j3 = env.job_ids[1:]
    await env.close(closing, {"required_skills": ["go"], "nice_to_have_skills": []})
    service = env.stats()

    go = await service.jobs_for_skill(session=ADMIN, skill="go")

    assert {job.job_id for job in go} == {j1, j2, j3}
    assert {job.job_id for job in await service.jobs_for_skill(session=ADMIN, skill="Go")} == {
        j1,
        j2,
        j3,
    }
    assert [job.job_id for job in await service.jobs_for_skill(session=ADMIN, skill="aws")] == [j3]
    assert await service.jobs_for_skill(session=ADMIN, skill="rust") == []


@pytest.mark.parametrize("role", [Role.CANDIDATE, Role.REFERRER])
async def test_only_hl_admin_reads_community_insights(env: Env, role: Role) -> None:
    await env.fixture()
    service = env.stats()
    await service.refresh()
    other = Session(account_identifier="acc-c1", role=role)

    with pytest.raises(Forbidden):
        await service.read(session=other)
    with pytest.raises(Forbidden):
        await service.jobs_for_skill(session=other, skill="go")
