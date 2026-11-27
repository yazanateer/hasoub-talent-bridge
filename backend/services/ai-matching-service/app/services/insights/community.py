"""CommunityStatsService: Community_Insights for HL_Admin (skill-gap-insights 4, 6).

``refresh`` rebuilds ``community_skill_stat`` from the stored Match_Results, Job and
Candidate snapshots and records an ``insights_run``, in one transaction (4.1, 4.7).
Only Eligible_Candidates (Approved_Active with Confirmed_CV_Facts) and Open_Jobs
count (6.4). The stored counts are exact; ``read`` hides every Candidate count from
1 up to one below the Small_Group_Threshold before anything leaves the service, so
no client can reveal it (4.4). Nothing here holds a Candidate identifier in its
output (4.3), reads notes or calls the Model_Client_Interface (6.1, 6.5).
"""

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import ColumnElement, column, delete, func, select, true
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.jobs import OPEN_STATUS
from app.models.candidate_snapshot import CandidateSnapshot
from app.models.insights import CommunitySkillStat, InsightsRun
from app.models.job_snapshot import JobSnapshot
from app.models.match_result import MatchResult
from app.models.match_task import MatchTask
from app.models.matching_enums import MatchTaskKind, MatchTaskStatus
from app.services.errors import Forbidden
from app.services.matching import APPROVED_ACTIVE, JobSummary, job_summary
from app.services.model_client import DEFAULT_LANGUAGE, Lang
from app.services.scorer import requirement_pairs
from app.services.session import Session
from app.services.skills import fold, label, normalize

_REFRESH_LOCK = "insights_refresh"
_SEVERITIES = ("required", "nice_to_have")


@dataclass(frozen=True)
class CommunityCount:
    """A Candidate count as it may leave the service: no value when hidden (4.4)."""

    value: int | None
    below_threshold: bool = False


@dataclass(frozen=True)
class CommunitySkillView:
    skill: str
    label: str
    jobs_required: int
    jobs_nice_to_have: int
    candidates_required_gap: CommunityCount
    candidates_any_gap: CommunityCount
    candidates_have: CommunityCount


@dataclass(frozen=True)
class CommunityInsightsView:
    skills: list[CommunitySkillView]
    open_jobs: int
    eligible_candidates: int
    computed_at: datetime | None
    updating: bool
    small_group_threshold: int


def hide_small(count: int, threshold: int) -> CommunityCount:
    """0 and counts at or above the threshold exactly; 1 to threshold minus 1 hidden (4.4)."""
    if 0 < count < threshold:
        return CommunityCount(value=None, below_threshold=True)
    return CommunityCount(value=count)


def _order_key(stat: CommunitySkillStat, threshold: int) -> tuple[int, int, int, int, str]:
    """Candidates with a required Gap, highest first (4.2).

    Exact counts at or above the threshold come first, then hidden counts, then 0.
    Hidden counts tie among themselves and fall back to Job counts and the token,
    never to the hidden value, so the order reveals nothing the number would not.
    """
    count = stat.candidates_required_gap
    if count >= threshold:
        rank, value = 0, -count
    elif count > 0:
        rank, value = 1, 0
    else:
        rank, value = 2, 0
    return (rank, value, -stat.jobs_required, -stat.jobs_nice_to_have, stat.skill)


def build_community(
    stats: Sequence[CommunitySkillStat],
    run: InsightsRun | None,
    *,
    threshold: int,
    updating: bool,
    language: Lang,
) -> CommunityInsightsView:
    """The admin view of the stored counts, small Candidate counts hidden. Pure."""
    skills = [
        CommunitySkillView(
            skill=stat.skill,
            label=label(stat.skill, language),
            jobs_required=stat.jobs_required,
            jobs_nice_to_have=stat.jobs_nice_to_have,
            candidates_required_gap=hide_small(stat.candidates_required_gap, threshold),
            candidates_any_gap=hide_small(stat.candidates_any_gap, threshold),
            candidates_have=hide_small(stat.candidates_have, threshold),
        )
        for stat in sorted(stats, key=lambda stat: _order_key(stat, threshold))
    ]
    return CommunityInsightsView(
        skills=skills,
        open_jobs=run.open_jobs if run else 0,
        eligible_candidates=run.eligible_candidates if run else 0,
        computed_at=run.computed_at if run else None,
        updating=updating,
        small_group_threshold=threshold,
    )


def job_requirements(jobs: Sequence[JobSnapshot]) -> tuple[Counter[str], Counter[str]]:
    """Open_Jobs per skill token as required and as nice-to-have, by the scorer's rule.

    A skill a Job lists in both is required only, and each Job counts once per
    skill, exactly as the score counts it (2.3).
    """
    required: Counter[str] = Counter()
    nice: Counter[str] = Counter()
    for job in jobs:
        required_pairs, nice_pairs = requirement_pairs(job.required_skills, job.nice_to_have_skills)
        required.update(token for _, token in required_pairs)
        nice.update(token for _, token in nice_pairs)
    return required, nice


def _eligible() -> list[ColumnElement[bool]]:
    """Eligible_Candidates: Approved_Active with Confirmed_CV_Facts."""
    return [
        CandidateSnapshot.eligible.is_(True),
        CandidateSnapshot.lifecycle_state == APPROVED_ACTIVE,
        CandidateSnapshot.facts_version_id.is_not(None),
    ]


class CommunityStatsService:
    def __init__(
        self,
        db: AsyncSession,
        *,
        threshold: int,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._db = db
        self._threshold = threshold
        self._clock = clock

    async def refresh(self) -> InsightsRun:
        """Replace every stored count and record the run, in one transaction (4.1, 4.7).

        Rows are the skills Open_Jobs ask for; a Gap on a skill no Open_Job asks for
        any more (a result not yet recomputed) is not counted.
        """
        # Two refreshes at once would interleave their delete and insert.
        await self._db.execute(select(func.pg_advisory_xact_lock(func.hashtext(_REFRESH_LOCK))))

        jobs = list(
            await self._db.scalars(select(JobSnapshot).where(JobSnapshot.status == OPEN_STATUS))
        )
        jobs_required, jobs_nice = job_requirements(jobs)
        skills = set(jobs_required) | set(jobs_nice)

        eligible = await self._db.scalar(
            select(func.count()).select_from(CandidateSnapshot).where(*_eligible())
        )
        required_gap, any_gap = await self._gap_counts()
        have = await self._have_counts()

        await self._db.execute(delete(CommunitySkillStat))
        self._db.add_all(
            CommunitySkillStat(
                skill=skill,
                jobs_required=jobs_required[skill],
                jobs_nice_to_have=jobs_nice[skill],
                candidates_required_gap=required_gap.get(skill, 0),
                candidates_any_gap=any_gap.get(skill, 0),
                candidates_have=have.get(skill, 0),
            )
            for skill in sorted(skills)
        )
        run = InsightsRun(
            computed_at=self._clock(), open_jobs=len(jobs), eligible_candidates=eligible or 0
        )
        self._db.add(run)
        await self._db.commit()
        return run

    async def _gap_counts(self) -> tuple[Mapping[str, int], Mapping[str, int]]:
        """Eligible_Candidates per Gap token: with a required Gap, and with any Gap.

        From their current results for Open_Jobs; each Candidate counts once per
        skill however many Jobs show the Gap. Unknown severities are skipped.
        """
        gaps = (
            func.jsonb_array_elements(
                func.coalesce(MatchResult.explanation["gaps"], func.jsonb_build_array())
            )
            .table_valued(column("value", JSONB))
            .lateral("gap")
        )
        token = gaps.c.value["requirement"].astext
        severity = gaps.c.value["severity"].astext
        rows = await self._db.execute(
            select(
                token,
                func.count(MatchResult.record_id.distinct()).filter(severity == "required"),
                func.count(MatchResult.record_id.distinct()),
            )
            .select_from(MatchResult)
            .join(JobSnapshot, JobSnapshot.job_id == MatchResult.job_id)
            .join(CandidateSnapshot, CandidateSnapshot.record_id == MatchResult.record_id)
            .join(gaps, true())
            .where(JobSnapshot.status == OPEN_STATUS, severity.in_(_SEVERITIES), *_eligible())
            .group_by(token)
        )
        required: dict[str, int] = {}
        any_: dict[str, int] = {}
        for skill, required_count, any_count in rows.all():
            required[skill] = required_count
            any_[skill] = any_count
        return required, any_

    async def _have_counts(self) -> Mapping[str, int]:
        """Eligible_Candidates whose confirmed profile shows each skill token."""
        skills = (
            select(
                func.unnest(CandidateSnapshot.skills).label("skill"),
                CandidateSnapshot.record_id,
            )
            .where(*_eligible())
            .subquery()
        )
        rows = await self._db.execute(
            select(skills.c.skill, func.count(skills.c.record_id.distinct())).group_by(
                skills.c.skill
            )
        )
        return {skill: count for skill, count in rows.all()}

    async def read(
        self, *, session: Session, language: Lang = DEFAULT_LANGUAGE
    ) -> CommunityInsightsView:
        """The stored Community_Insights with small counts hidden; HL_Admin only (4.6)."""
        self._require_admin(session)
        run = await self._db.scalar(
            select(InsightsRun).order_by(InsightsRun.computed_at.desc()).limit(1)
        )
        stats = list(await self._db.scalars(select(CommunitySkillStat)))
        pending = await self._db.scalar(
            select(func.count())
            .select_from(MatchTask)
            .where(
                MatchTask.kind == MatchTaskKind.INSIGHTS_REFRESH,
                MatchTask.status.in_((MatchTaskStatus.QUEUED, MatchTaskStatus.PROCESSING)),
            )
        )
        return build_community(
            stats,
            run,
            threshold=self._threshold,
            updating=bool(pending),
            language=language,
        )

    async def jobs_for_skill(self, *, session: Session, skill: str) -> list[JobSummary]:
        """The Open_Jobs that ask for ``skill``, required or nice-to-have (4.5); HL_Admin only."""
        self._require_admin(session)
        token = normalize(skill) or fold(skill)
        jobs = await self._db.scalars(
            select(JobSnapshot)
            .where(JobSnapshot.status == OPEN_STATUS)
            .order_by(JobSnapshot.title, JobSnapshot.job_id)
        )
        found: list[JobSummary] = []
        for job in jobs:
            required, nice = requirement_pairs(job.required_skills, job.nice_to_have_skills)
            if any(canonical == token for _, canonical in (*required, *nice)):
                found.append(job_summary(job))
        return found

    @staticmethod
    def _require_admin(session: Session) -> None:
        if not session.is_admin:
            raise Forbidden()
