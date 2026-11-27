"""Response shapes of the skill-insights routes (skill-gap-insights).

The Candidate shapes (``SkillInsightsSelf`` and what it holds) carry the
Candidate's own Gaps, scores and Bands only: no score breakdown, no other
Candidate, no count of other Candidates and no rank among them (1.8, 6.6). They
pass ``self_checked`` like every ``*Self`` shape. No sentence is generated here;
the wording lives in the Frontend's i18n files (2.5, 3.2).

The HL_Admin shapes (``CommunityInsightsOut`` and what it holds) carry counts per
skill only: no Candidate name, identifier or per-Candidate row (4.3), and a
Candidate count below the Small_Group_Threshold arrives with no value at all (4.4).
"""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, HttpUrl

from app.schemas.matching import BandOut, JobSummaryOut, NotConfirmedOut, _Shape

__all__ = [
    "CommunityInsightsOut",
    "CourseLinkIn",
    "CourseLinkUpdateIn",
    "CommunitySkillOut",
    "CountOut",
    "CourseLinkOut",
    "JobLiftOut",
    "NotApprovedOut",
    "NotConfirmedOut",
    "SkillGapOut",
    "SkillInsightsSelf",
]


class JobLiftOut(_Shape):
    """One Open_Job behind a Skill_Gap: the Candidate's own score and Band for it."""

    job: JobSummaryOut
    severity: Literal["required", "nice_to_have"]
    score: int
    band: BandOut
    # The Band with this one skill shown in practice; None: no estimate (2.4).
    band_if_shown: BandOut | None


class CourseLinkIn(BaseModel):
    """A new Course_Link (5.1). Address and title are checked by the service, which
    names the broken rule (``invalid_course_url`` with ``detail.reason``), so they
    are plain strings here."""

    skill: str
    title: str
    url: str


class CourseLinkUpdateIn(BaseModel):
    """A Course_Link's new title and address (5.2); the skill does not change."""

    title: str
    url: str


class CourseLinkOut(_Shape):
    """A HasoubLabs course or workshop for a skill (5.1)."""

    id: UUID
    skill: str
    title: str
    url: HttpUrl


class SkillGapOut(_Shape):
    """One skill the open jobs ask for that the Candidate's profile does not show."""

    # Canonical token, or the folded name as the Job wrote it (3.4).
    skill: str
    # Display name in the request language; the token itself when none is configured (3.3).
    label: str
    required_jobs: int
    nice_to_have_jobs: int
    # Jobs whose Band would rise; None when any Job behind it has no estimate (2.4).
    band_lift: int | None
    jobs: list[JobLiftOut]
    # Empty when HasoubLabs attached none; nothing is suggested instead (5.4).
    course_links: list[CourseLinkOut]


class SkillInsightsSelf(_Shape):
    """A Candidate's own Skill_Insights."""

    status: Literal["ok"] = "ok"
    # An empty list means "no missing skills" (1.7).
    skills: list[SkillGapOut]
    # Open_Jobs the view was built from (1.4).
    open_jobs: int
    # Newest computed_at among the results used; None when there are none (1.4).
    computed_at: datetime | None
    # Any result used is Stale (6.3).
    updating: bool


class NotApprovedOut(_Shape):
    """The Candidate is not Approved_Active, so no insights are shown (1.5)."""

    status: Literal["not_approved"] = "not_approved"


class CountOut(_Shape):
    """A Candidate count; above zero and below the threshold it has no value (4.4)."""

    value: int | None
    below_threshold: bool = False


class CommunitySkillOut(_Shape):
    """One skill across Open_Jobs and Eligible_Candidates (4.1). Counts only (4.3)."""

    skill: str
    label: str
    jobs_required: int
    jobs_nice_to_have: int
    candidates_required_gap: CountOut
    candidates_any_gap: CountOut
    candidates_have: CountOut


class CommunityInsightsOut(_Shape):
    """Community_Insights for HL_Admin (4.1, 4.2, 4.7)."""

    skills: list[CommunitySkillOut]
    # What the stored counts were built from, and when (4.7); 0 and None before the first refresh.
    open_jobs: int
    eligible_candidates: int
    computed_at: datetime | None
    # An INSIGHTS_REFRESH is queued or running (6.3).
    updating: bool
    small_group_threshold: int
