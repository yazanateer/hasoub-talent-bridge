"""HL_Admin dashboard reads owned by job-service
(admin-dashboard-and-analytics 2.3-2.6, 5, 6.5, 7).

HL_Admin only (router-level); the service re-checks the role. Read-only.
"""

from typing import Any

from fastapi import APIRouter, Depends

from app.api.deps import get_job_dashboard_service, require_role
from app.models.enums import JobSource, JobStatus
from app.schemas.dashboard import (
    JobAttentionItem,
    JobAttentionRule,
    JobsOverview,
    JobsSort,
    ReferralJobRank,
)
from app.schemas.errors import ErrorResponse
from app.services.dashboard import JobDashboardService
from app.services.session import Role, Session

_admin = require_role(Role.HL_ADMIN)

router = APIRouter(dependencies=[Depends(_admin)])


def _errors(*codes: int) -> dict[int | str, dict[str, Any]]:
    return {code: {"model": ErrorResponse} for code in codes}


@router.get(
    "/attention/jobs",
    response_model=list[JobAttentionItem],
    responses=_errors(401, 403, 422, 503),
    summary="Open jobs without interest, and Open jobs about to expire",
)
async def attention_jobs(
    rule: JobAttentionRule | None = None,
    session: Session = Depends(_admin),  # noqa: B008
    dashboard: JobDashboardService = Depends(get_job_dashboard_service),  # noqa: B008
) -> list[JobAttentionItem]:
    return await dashboard.attention_jobs(session=session, rule=rule)


@router.get(
    "/jobs",
    response_model=JobsOverview,
    responses=_errors(401, 403, 413, 422),
    summary="Every job with its counts, for the Jobs view",
)
async def jobs_overview(
    source: JobSource | None = None,
    status: JobStatus | None = None,
    sort: JobsSort = JobsSort.EXPIRY,
    session: Session = Depends(_admin),  # noqa: B008
    dashboard: JobDashboardService = Depends(get_job_dashboard_service),  # noqa: B008
) -> JobsOverview:
    return await dashboard.jobs_overview(session=session, source=source, status=status, sort=sort)


@router.get(
    "/analytics/referral-jobs",
    response_model=list[ReferralJobRank],
    responses=_errors(401, 403, 503),
    summary="Referral jobs by submitted applications",
)
async def referral_ranking(
    session: Session = Depends(_admin),  # noqa: B008
    dashboard: JobDashboardService = Depends(get_job_dashboard_service),  # noqa: B008
) -> list[ReferralJobRank]:
    return await dashboard.referral_ranking(session=session)
