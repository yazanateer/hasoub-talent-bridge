"""Skill-gap-insights routes: a Candidate's own Skill_Insights, and HL_Admin's
Community_Insights and Course_Links.

Thin routes. The role check is here and the services check it again, so 401
precedes 403 and no route is guarded by one check alone (4.6, 5.6). A Candidate
has no route that names another Candidate: their own record comes from the
session (1.8), and their payload goes through ``self_checked`` (6.6). Nothing
here calls the Model_Client_Interface or reads notes (6.1, 6.5).
"""

import uuid

from fastapi import APIRouter, Depends, Response, status

from app.api.deps import (
    get_community_stats,
    get_course_link_service,
    get_language,
    get_skill_insight_service,
    require_role,
)
from app.schemas.errors import ErrorResponse
from app.schemas.insights import (
    CommunityInsightsOut,
    CourseLinkIn,
    CourseLinkOut,
    CourseLinkUpdateIn,
    NotApprovedOut,
    NotConfirmedOut,
    SkillInsightsSelf,
)
from app.schemas.matching import JobSummaryOut, self_checked
from app.services.insights.candidate import NotApproved, SkillInsightService
from app.services.insights.community import CommunityStatsService
from app.services.insights.course_links import CourseLinkService
from app.services.matching import NotConfirmed
from app.services.model_client import Lang
from app.services.session import Role, Session

router = APIRouter(tags=["insights"])
_candidate = require_role(Role.CANDIDATE)
_admin = require_role(Role.HL_ADMIN)

_LINK_ERRORS: dict[int | str, dict[str, object]] = {
    status.HTTP_422_UNPROCESSABLE_CONTENT: {
        "model": ErrorResponse,
        "description": "invalid_course_url (detail.reason), unknown_skill or validation_error.",
    },
}


# --- Candidate --------------------------------------------------------------------


@router.get(
    "/insights/me",
    response_model=SkillInsightsSelf | NotConfirmedOut | NotApprovedOut,
)
async def own_insights(
    session: Session = Depends(_candidate),  # noqa: B008
    language: Lang = Depends(get_language),  # noqa: B008
    insights: SkillInsightService = Depends(get_skill_insight_service),  # noqa: B008
) -> SkillInsightsSelf | NotConfirmedOut | NotApprovedOut:
    """The skills the open jobs ask for that the Candidate's profile does not show (1.1).

    ``cv_not_confirmed`` before a CV is confirmed (1.6), ``not_approved`` while the
    Candidate is not Approved_Active (1.5); ``skills: []`` when nothing is missing (1.7).
    """
    result = await insights.for_self(session=session, language=language)
    if isinstance(result, NotConfirmed):
        return NotConfirmedOut()
    if isinstance(result, NotApproved):
        return NotApprovedOut()
    return self_checked(SkillInsightsSelf.model_validate(result))


# --- HL_Admin: Community_Insights -----------------------------------------------------


@router.get("/admin/insights/skills", response_model=CommunityInsightsOut)
async def community_insights(
    session: Session = Depends(_admin),  # noqa: B008
    language: Lang = Depends(get_language),  # noqa: B008
    stats: CommunityStatsService = Depends(get_community_stats),  # noqa: B008
) -> CommunityInsightsOut:
    """Counts per skill, small Candidate counts hidden (4.1, 4.4); no Candidate named (4.3)."""
    view = await stats.read(session=session, language=language)
    return CommunityInsightsOut.model_validate(view)


@router.get("/admin/insights/skills/{skill:path}/jobs", response_model=list[JobSummaryOut])
async def jobs_for_skill(
    skill: str,
    session: Session = Depends(_admin),  # noqa: B008
    stats: CommunityStatsService = Depends(get_community_stats),  # noqa: B008
) -> list[JobSummaryOut]:
    """The Open_Jobs that ask for the skill (4.5). ``skill`` may hold a slash (``ci/cd``)."""
    jobs = await stats.jobs_for_skill(session=session, skill=skill)
    return [JobSummaryOut.model_validate(job) for job in jobs]


# --- HL_Admin: Course_Links -------------------------------------------------------------


@router.get("/admin/insights/course-links", response_model=list[CourseLinkOut])
async def list_course_links(
    session: Session = Depends(_admin),  # noqa: B008
    links: CourseLinkService = Depends(get_course_link_service),  # noqa: B008
) -> list[CourseLinkOut]:
    return [CourseLinkOut.model_validate(link) for link in await links.list_all(session=session)]


@router.post(
    "/admin/insights/course-links",
    status_code=status.HTTP_201_CREATED,
    response_model=CourseLinkOut,
    responses={
        **_LINK_ERRORS,
        status.HTTP_409_CONFLICT: {
            "model": ErrorResponse,
            "description": "too_many_course_links: the skill already has the most allowed.",
        },
    },
)
async def create_course_link(
    body: CourseLinkIn,
    session: Session = Depends(_admin),  # noqa: B008
    links: CourseLinkService = Depends(get_course_link_service),  # noqa: B008
) -> CourseLinkOut:
    """Attach a course to a skill (5.1); the change is recorded with actor and time (5.5)."""
    link = await links.create(session=session, skill=body.skill, title=body.title, url=body.url)
    return CourseLinkOut.model_validate(link)


@router.put(
    "/admin/insights/course-links/{link_id}",
    response_model=CourseLinkOut,
    responses={
        **_LINK_ERRORS,
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse, "description": "No such link."},
    },
)
async def update_course_link(
    link_id: uuid.UUID,
    body: CourseLinkUpdateIn,
    session: Session = Depends(_admin),  # noqa: B008
    links: CourseLinkService = Depends(get_course_link_service),  # noqa: B008
) -> CourseLinkOut:
    """Change a course's title and address (5.2)."""
    link = await links.update(session=session, link_id=link_id, title=body.title, url=body.url)
    return CourseLinkOut.model_validate(link)


@router.delete(
    "/admin/insights/course-links/{link_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses={status.HTTP_404_NOT_FOUND: {"model": ErrorResponse, "description": "No such link."}},
)
async def remove_course_link(
    link_id: uuid.UUID,
    session: Session = Depends(_admin),  # noqa: B008
    links: CourseLinkService = Depends(get_course_link_service),  # noqa: B008
) -> Response:
    """Remove a course from its skill (5.2); its history stays (5.5)."""
    await links.remove(session=session, link_id=link_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
