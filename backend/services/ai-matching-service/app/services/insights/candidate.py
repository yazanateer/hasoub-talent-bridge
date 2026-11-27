"""SkillInsightService: one Candidate's Skill_Insights (skill-gap-insights 1, 2, 3, 6).

Built only from the Candidate's own stored Match_Results for Open_Jobs: every
Skill_Gap is a Gap the scorer already wrote, so the page can never disagree with
the matches page and no skill is added, inferred or renamed (3.1). Nothing here
calls the Model_Client_Interface (6.1); a Stale result is still used and marks
the view as updating (6.3). The caller is found by their own session only, so no
other Candidate can be reached or counted (1.8, 6.6).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.jobs import OPEN_STATUS
from app.core.config import BandThresholds
from app.models.candidate_snapshot import CandidateSnapshot
from app.models.insights import CourseLink
from app.models.job_snapshot import JobSnapshot
from app.models.match_result import MatchResult
from app.models.matching_enums import Band
from app.services.errors import Forbidden
from app.services.insights.band_lift import band_rises, lifted_band, requirement_counts
from app.services.insights.course_links import CourseLinkService
from app.services.matching import APPROVED_ACTIVE, JobSummary, NotConfirmed, gaps_of, job_summary
from app.services.model_client import DEFAULT_LANGUAGE, Lang
from app.services.session import Role, Session
from app.services.skills import label

Severity = Literal["required", "nice_to_have"]
_SEVERITIES: tuple[Severity, ...] = ("required", "nice_to_have")


@dataclass(frozen=True)
class NotApproved:
    """The Candidate is not Approved_Active, so no Skill_Gaps are shown (1.5)."""

    status: str = "not_approved"


@dataclass(frozen=True)
class JobLift:
    job: JobSummary
    severity: Severity
    score: int
    band: Band
    band_if_shown: Band | None


@dataclass(frozen=True)
class SkillGapView:
    skill: str
    label: str
    required_jobs: int
    nice_to_have_jobs: int
    band_lift: int | None
    jobs: list[JobLift]
    course_links: list[CourseLink] = field(default_factory=list)


@dataclass(frozen=True)
class SkillInsightsView:
    skills: list[SkillGapView]
    open_jobs: int
    computed_at: datetime | None
    updating: bool
    status: str = "ok"


def gap_tokens(rows: Sequence[tuple[MatchResult, JobSnapshot]]) -> set[str]:
    """Every skill token named by a Gap in these results."""
    return {gap.requirement for result, _ in rows for gap in gaps_of(result.explanation)}


def build_insights(
    rows: Sequence[tuple[MatchResult, JobSnapshot]],
    *,
    bands: BandThresholds,
    links: Mapping[str, Sequence[CourseLink]],
    language: Lang,
) -> SkillInsightsView:
    """Group the Gaps of one Candidate's results for Open_Jobs by skill. Pure.

    Per skill: how many Jobs ask for it as required and as nice-to-have (1.2); each
    Job with the Candidate's own score and Band and the Band with the skill shown
    (1.3, 2.2); how many of those Bands would rise, or None when any Job has no
    estimate (2.1, 2.4). Skills are ordered by required count, then total count,
    then token (1.1); Jobs within a skill by required first, then best score.
    """
    by_skill: dict[str, list[JobLift]] = {}
    for result, job in rows:
        counts = requirement_counts(job)
        seen: set[str] = set()
        for gap in gaps_of(result.explanation):
            # A stored severity outside the scorer's two is never guessed at.
            if gap.severity not in _SEVERITIES or gap.requirement in seen:
                continue
            seen.add(gap.requirement)
            by_skill.setdefault(gap.requirement, []).append(
                JobLift(
                    job=job_summary(job),
                    severity=gap.severity,
                    score=result.score,
                    band=result.band,
                    band_if_shown=lifted_band(result.components, gap.severity, counts, bands),
                )
            )

    skills: list[SkillGapView] = []
    for token, jobs in by_skill.items():
        jobs.sort(
            key=lambda lift: (
                lift.severity != "required",
                -lift.score,
                lift.job.title,
                lift.job.job_id,
            )
        )
        estimable = all(lift.band_if_shown is not None for lift in jobs)
        skills.append(
            SkillGapView(
                skill=token,
                label=label(token, language),
                required_jobs=sum(lift.severity == "required" for lift in jobs),
                nice_to_have_jobs=sum(lift.severity == "nice_to_have" for lift in jobs),
                band_lift=(
                    sum(band_rises(lift.band, lift.band_if_shown) for lift in jobs)
                    if estimable
                    else None
                ),
                jobs=jobs,
                course_links=list(links.get(token, ())),
            )
        )
    skills.sort(key=lambda gap: (-gap.required_jobs, -len(gap.jobs), gap.skill))

    return SkillInsightsView(
        skills=skills,
        open_jobs=len(rows),
        computed_at=max((result.computed_at for result, _ in rows), default=None),
        updating=any(result.stale for result, _ in rows),
    )


class SkillInsightService:
    def __init__(self, db: AsyncSession, bands: BandThresholds, links: CourseLinkService) -> None:
        self._db = db
        self._bands = bands
        self._links = links

    async def for_self(
        self, *, session: Session, language: Lang = DEFAULT_LANGUAGE
    ) -> SkillInsightsView | NotConfirmed | NotApproved:
        """The caller's own Skill_Insights.

        ``NotConfirmed`` until a CV version is confirmed (1.6), ``NotApproved`` while
        the Candidate is not Approved_Active (1.5); otherwise the view, with an empty
        skill list when no Open_Job shows a Gap (1.7).
        """
        candidate = await self._own_snapshot(session)
        if candidate is None or candidate.facts_version_id is None:
            return NotConfirmed()
        if candidate.lifecycle_state != APPROVED_ACTIVE:
            return NotApproved()
        rows = await self._rows(candidate.record_id)
        links = await self._links.for_skills(gap_tokens(rows))
        return build_insights(rows, bands=self._bands, links=links, language=language)

    async def _own_snapshot(self, session: Session) -> CandidateSnapshot | None:
        """The caller's own snapshot, as ``MatchService`` finds it; nobody else's (1.8)."""
        if session.role is not Role.CANDIDATE:
            raise Forbidden()
        return await self._db.scalar(
            select(CandidateSnapshot)
            .where(CandidateSnapshot.account_identifier == session.account_identifier)
            .order_by(CandidateSnapshot.synced_at.desc())
            .limit(1)
        )

    async def _rows(self, record_id: str) -> list[tuple[MatchResult, JobSnapshot]]:
        """The Candidate's current results for Open_Jobs only (6.4)."""
        rows = await self._db.execute(
            select(MatchResult, JobSnapshot)
            .join(JobSnapshot, JobSnapshot.job_id == MatchResult.job_id)
            .where(MatchResult.record_id == record_id, JobSnapshot.status == OPEN_STATUS)
            .order_by(JobSnapshot.job_id)
        )
        return [(result, job) for result, job in rows.tuples().all()]
