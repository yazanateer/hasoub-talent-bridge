"""Job_Read_Contract, v1 (referrers-and-jobs Requirement 12).

Service-to-service only: authenticated by ``X-Internal-Api-Key`` and never routed
publicly. The key dependency runs before any handler, so a missing or wrong key
executes no read (12.1). Answering calls no other service (12.10).
"""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_contract_job_service, require_internal_api_key
from app.models.enums import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, JobSource, JobStatus
from app.schemas.common import Page
from app.schemas.errors import ErrorResponse
from app.schemas.job_contract import (
    STATUS_SEMANTICS,
    JobContractBatchIn,
    JobContractBatchRead,
    JobContractRead,
)
from app.services.contract_jobs import ContractJobService
from app.services.job_queries import JobFilters, PageRequest

router = APIRouter(dependencies=[Depends(require_internal_api_key)])

_read_errors: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (401, 404)
}
_list_errors: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (401, 422)
}


@router.get(
    "/{job_id}",
    response_model=JobContractRead,
    responses=_read_errors,
    summary="Read one job",
    description=STATUS_SEMANTICS,
)
async def read_job(
    job_id: uuid.UUID,
    jobs: ContractJobService = Depends(get_contract_job_service),  # noqa: B008
) -> JobContractRead:
    return await jobs.read(job_id=job_id)


@router.post(
    "/batch",
    response_model=JobContractBatchRead,
    responses=_list_errors,
    summary="Read up to 100 jobs by id (read-only; POST only because it carries a body)",
    description=STATUS_SEMANTICS,
)
async def read_batch(
    body: JobContractBatchIn,
    jobs: ContractJobService = Depends(get_contract_job_service),  # noqa: B008
) -> JobContractBatchRead:
    return await jobs.batch(job_ids=body.ids)


@router.get(
    "",
    response_model=Page[JobContractRead],
    responses=_list_errors,
    summary="List jobs, newest first",
    description=STATUS_SEMANTICS,
)
async def list_jobs(
    status_: JobStatus | None = Query(default=None, alias="status"),  # noqa: B008
    source: JobSource | None = None,
    is_open: bool | None = None,
    posted_by: uuid.UUID | None = None,
    limit: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    cursor: str | None = None,
    jobs: ContractJobService = Depends(get_contract_job_service),  # noqa: B008
) -> Page[JobContractRead]:
    return await jobs.list_jobs(
        filters=JobFilters(status=status_, source=source, is_open=is_open, posted_by=posted_by),
        page=PageRequest(limit=limit, cursor=cursor),
    )
