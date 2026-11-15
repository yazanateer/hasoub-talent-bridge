"""HL_Admin job endpoints (referrers-and-jobs Requirements 10, 14).

Router-level ``HL_Admin`` check; AdminJobService re-checks it independently.
No route writes to ``/history``: write verbs there answer 405 (8.11).
"""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import get_admin_job_service, require_role
from app.models.enums import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, JobSource, JobStatus
from app.schemas.common import Page
from app.schemas.errors import ErrorResponse
from app.schemas.job_admin import JobAdminDetail, JobAdminListItem, JobStatusHistoryEntry
from app.schemas.job_input import JobCreateIn, JobPatchIn, JobStatusChangeIn
from app.services.admin_jobs import AdminJobService
from app.services.job_queries import MAX_QUERY_LENGTH, JobFilters, PageRequest
from app.services.session import Role, Session

router = APIRouter()

_errors: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 422, 503)
}

admin_only = require_role(Role.HL_ADMIN)


@router.post(
    "", response_model=JobAdminDetail, status_code=status.HTTP_201_CREATED, responses=_errors
)
async def create_job(
    body: JobCreateIn,
    session: Session = Depends(admin_only),  # noqa: B008
    jobs: AdminJobService = Depends(get_admin_job_service),  # noqa: B008
) -> JobAdminDetail:
    """Create an HL-posted job with the company's application URL (10.1)."""
    return await jobs.create(session=session, body=body)


@router.get("", response_model=Page[JobAdminListItem], responses=_errors)
async def list_jobs(
    source: JobSource | None = None,
    status_: JobStatus | None = Query(default=None, alias="status"),  # noqa: B008
    q: str | None = Query(default=None, max_length=MAX_QUERY_LENGTH),
    limit: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    cursor: str | None = None,
    session: Session = Depends(admin_only),  # noqa: B008
    jobs: AdminJobService = Depends(get_admin_job_service),  # noqa: B008
) -> Page[JobAdminListItem]:
    """Every job in every status, newest first; filters by source, status and text (14.1-14.3)."""
    return await jobs.list_jobs(
        session=session,
        filters=JobFilters(source=source, status=status_, q=q),
        page=PageRequest(limit=limit, cursor=cursor),
    )


@router.get("/{job_id}", response_model=JobAdminDetail, responses=_errors)
async def read_job(
    job_id: uuid.UUID,
    session: Session = Depends(admin_only),  # noqa: B008
    jobs: AdminJobService = Depends(get_admin_job_service),  # noqa: B008
) -> JobAdminDetail:
    return await jobs.read(session=session, job_id=job_id)


@router.patch("/{job_id}", response_model=JobAdminDetail, responses=_errors)
async def edit_job(
    job_id: uuid.UUID,
    body: JobPatchIn,
    session: Session = Depends(admin_only),  # noqa: B008
    jobs: AdminJobService = Depends(get_admin_job_service),  # noqa: B008
) -> JobAdminDetail:
    return await jobs.patch(session=session, job_id=job_id, body=body)


@router.post("/{job_id}/status", response_model=JobAdminDetail, responses=_errors)
async def change_status(
    job_id: uuid.UUID,
    body: JobStatusChangeIn,
    session: Session = Depends(admin_only),  # noqa: B008
    jobs: AdminJobService = Depends(get_admin_job_service),  # noqa: B008
) -> JobAdminDetail:
    return await jobs.change_status(session=session, job_id=job_id, target=body.status)


@router.get("/{job_id}/history", response_model=list[JobStatusHistoryEntry], responses=_errors)
async def job_history(
    job_id: uuid.UUID,
    session: Session = Depends(admin_only),  # noqa: B008
    jobs: AdminJobService = Depends(get_admin_job_service),  # noqa: B008
) -> list[JobStatusHistoryEntry]:
    """All Job_Status_History entries, oldest first (8.12)."""
    return await jobs.history(session=session, job_id=job_id)
