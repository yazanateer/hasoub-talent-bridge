"""Applied_Jobs_Contract, v1 (job-alerts 1.4, NFR 2.1).

Service-to-service only: authenticated by ``X-Internal-Api-Key`` and never routed
publicly. The key dependency runs before the handler, so a missing or wrong key
executes no read. Answering calls no other service.
"""

from typing import Any

from fastapi import APIRouter, Depends

from app.api.deps import get_applied_jobs_service, require_internal_api_key
from app.schemas.contract import APPLIED_JOBS_SEMANTICS, AppliedJobsIn, AppliedJobsRead
from app.schemas.errors import ErrorResponse
from app.services.applied_jobs import AppliedJobsService

router = APIRouter(dependencies=[Depends(require_internal_api_key)])

_errors: dict[int | str, dict[str, Any]] = {code: {"model": ErrorResponse} for code in (401, 422)}


@router.post(
    "",
    response_model=AppliedJobsRead,
    responses=_errors,
    summary="Jobs applied to, for up to 100 accounts (read-only; POST carries the body)",
    description=APPLIED_JOBS_SEMANTICS,
)
async def read_applied_jobs(
    body: AppliedJobsIn,
    applied: AppliedJobsService = Depends(get_applied_jobs_service),  # noqa: B008
) -> AppliedJobsRead:
    return AppliedJobsRead(applied=await applied.applied(body.account_ids))
