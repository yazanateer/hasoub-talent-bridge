"""HL_Admin dashboard reads owned by candidate-service
(admin-dashboard-and-analytics 1.1, 1.4, 2.2, 3, 4, 6.1, 6.3, 6.4, 6.9, 7).

HL_Admin only (router-level); the service re-checks the role. Read-only: there
is no write route here (2.9, 4.4).
"""

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_dashboard_service, require_role
from app.models.enums import LifecycleState
from app.schemas.dashboard import (
    CandidateAnalytics,
    InactiveCandidate,
    PipelineCounts,
    PipelinePage,
    QueueCandidate,
    TodayMeeting,
)
from app.schemas.errors import ErrorResponse
from app.services.dashboard import (
    DEFAULT_PIPELINE_LIMIT,
    MAX_PIPELINE_LIMIT,
    MAX_QUERY_LENGTH,
    DashboardService,
)
from app.services.session import Role, Session

_admin = require_role(Role.HL_ADMIN)

router = APIRouter(dependencies=[Depends(_admin)])


def _errors(*codes: int) -> dict[int | str, dict[str, Any]]:
    return {code: {"model": ErrorResponse} for code in codes}


@router.get(
    "/queue/registered",
    response_model=list[QueueCandidate],
    responses=_errors(401, 403),
    summary="Registered candidates, longest waiting first",
)
async def registered_queue(
    session: Session = Depends(_admin),  # noqa: B008
    dashboard: DashboardService = Depends(get_dashboard_service),  # noqa: B008
) -> list[QueueCandidate]:
    return await dashboard.registered_queue(session=session)


@router.get(
    "/attention/candidates",
    response_model=list[InactiveCandidate],
    responses=_errors(401, 403, 503),
    summary="Approved_Active candidates without activity for the threshold",
)
async def inactive_candidates(
    session: Session = Depends(_admin),  # noqa: B008
    dashboard: DashboardService = Depends(get_dashboard_service),  # noqa: B008
) -> list[InactiveCandidate]:
    return await dashboard.inactive_candidates(session=session)


@router.get(
    "/today",
    response_model=list[TodayMeeting],
    responses=_errors(401, 403),
    summary="Confirmed one-on-ones starting today in the business time zone",
)
async def today(
    session: Session = Depends(_admin),  # noqa: B008
    dashboard: DashboardService = Depends(get_dashboard_service),  # noqa: B008
) -> list[TodayMeeting]:
    return await dashboard.today(session=session)


@router.get(
    "/pipeline/counts",
    response_model=PipelineCounts,
    responses=_errors(401, 403, 422),
    summary="Candidates per lifecycle state over the whole pipeline",
)
async def pipeline_counts(
    include_declined: bool = False,
    q: str | None = Query(default=None, max_length=MAX_QUERY_LENGTH),
    session: Session = Depends(_admin),  # noqa: B008
    dashboard: DashboardService = Depends(get_dashboard_service),  # noqa: B008
) -> PipelineCounts:
    return await dashboard.pipeline_counts(session=session, include_declined=include_declined, q=q)


@router.get(
    "/pipeline",
    response_model=PipelinePage,
    responses=_errors(401, 403, 422),
    summary="One page of the pipeline",
)
async def pipeline_page(
    state: LifecycleState | None = None,
    q: str | None = Query(default=None, max_length=MAX_QUERY_LENGTH),
    include_declined: bool = False,
    limit: int = Query(default=DEFAULT_PIPELINE_LIMIT, ge=1, le=MAX_PIPELINE_LIMIT),
    cursor: str | None = None,
    session: Session = Depends(_admin),  # noqa: B008
    dashboard: DashboardService = Depends(get_dashboard_service),  # noqa: B008
) -> PipelinePage:
    return await dashboard.pipeline_page(
        session=session,
        state=state,
        q=q,
        include_declined=include_declined,
        limit=limit,
        cursor=cursor,
    )


@router.get(
    "/analytics/candidates",
    response_model=CandidateAnalytics,
    responses=_errors(401, 403, 422),
    summary="Candidates per state, placements per month and the median days to placement",
)
async def candidate_analytics(
    start: date | None = Query(default=None, alias="from"),  # noqa: B008
    end: date | None = Query(default=None, alias="to"),  # noqa: B008
    session: Session = Depends(_admin),  # noqa: B008
    dashboard: DashboardService = Depends(get_dashboard_service),  # noqa: B008
) -> CandidateAnalytics:
    return await dashboard.candidate_analytics(session=session, start=start, end=end)
