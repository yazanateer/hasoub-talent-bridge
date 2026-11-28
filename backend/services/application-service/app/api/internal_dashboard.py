"""Job_Application_Count_Contract v1 and Candidate_Activity_Contract v1
(admin-dashboard-and-analytics 2.2, 2.3, 5.2, 5.3, 7.5, NFR 2.1).

Service-to-service only: authenticated by ``X-Internal-Api-Key`` and never routed
publicly. The key dependency runs before the handler, so a missing or wrong key
executes no read. Answering calls no other service. Integers, identifiers and
timestamps only.
"""

from typing import Any

from fastapi import APIRouter, Depends

from app.api.deps import get_dashboard_service, require_internal_api_key
from app.schemas.dashboard import (
    CANDIDATE_ACTIVITY_SEMANTICS,
    JOB_APPLICATION_COUNTS_SEMANTICS,
    CandidateActivityIn,
    CandidateActivityRead,
    JobApplicationCountsIn,
    JobApplicationCountsRead,
)
from app.schemas.errors import ErrorResponse
from app.services.dashboard import ApplicationDashboardService

_errors: dict[int | str, dict[str, Any]] = {code: {"model": ErrorResponse} for code in (401, 422)}

job_counts_router = APIRouter(dependencies=[Depends(require_internal_api_key)])
candidate_activity_router = APIRouter(dependencies=[Depends(require_internal_api_key)])


@job_counts_router.post(
    "",
    response_model=JobApplicationCountsRead,
    responses=_errors,
    summary="Interested and submitted counts for up to 100 jobs (read-only)",
    description=JOB_APPLICATION_COUNTS_SEMANTICS,
)
async def read_job_application_counts(
    body: JobApplicationCountsIn,
    dashboard: ApplicationDashboardService = Depends(get_dashboard_service),  # noqa: B008
) -> JobApplicationCountsRead:
    return JobApplicationCountsRead(counts=await dashboard.job_counts(body.job_ids))


@candidate_activity_router.post(
    "",
    response_model=CandidateActivityRead,
    responses=_errors,
    summary="Newest candidate-made status change for up to 100 accounts (read-only)",
    description=CANDIDATE_ACTIVITY_SEMANTICS,
)
async def read_candidate_activity(
    body: CandidateActivityIn,
    dashboard: ApplicationDashboardService = Depends(get_dashboard_service),  # noqa: B008
) -> CandidateActivityRead:
    return CandidateActivityRead(last_activity=await dashboard.candidate_activity(body.account_ids))
