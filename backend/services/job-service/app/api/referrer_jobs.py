"""Referrer job endpoints (referrers-and-jobs Requirements 6, 11, 13).

Router-level ``Referrer`` check; ReferrerJobService re-checks the role and the
Referrer's approval on every call. The list takes no ``posted_by`` or ``is_open``
parameter, so nothing can widen the Referrer's own-jobs scope (16.4).
"""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import get_referrer_job_service, require_role
from app.models.enums import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from app.schemas.common import Page
from app.schemas.errors import ErrorResponse
from app.schemas.job_admin import JobStatusHistoryEntry
from app.schemas.job_input import JobCreateIn, JobPatchIn, JobStatusChangeIn
from app.schemas.job_referrer import JobReferrerRead
from app.services.job_queries import PageRequest
from app.services.referrer_jobs import ReferrerJobService
from app.services.session import Role, Session

router = APIRouter()

_errors: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 422, 503)
}

referrer_only = require_role(Role.REFERRER)


@router.post(
    "", response_model=JobReferrerRead, status_code=status.HTTP_201_CREATED, responses=_errors
)
async def create_job(
    body: JobCreateIn,
    session: Session = Depends(referrer_only),  # noqa: B008
    jobs: ReferrerJobService = Depends(get_referrer_job_service),  # noqa: B008
) -> JobReferrerRead:
    """Post a referral job; ``application_link`` is the personal referral link (11.1)."""
    return await jobs.create(session=session, body=body)


@router.get("", response_model=Page[JobReferrerRead], responses=_errors)
async def list_jobs(
    limit: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    cursor: str | None = None,
    session: Session = Depends(referrer_only),  # noqa: B008
    jobs: ReferrerJobService = Depends(get_referrer_job_service),  # noqa: B008
) -> Page[JobReferrerRead]:
    """The Referrer's own referral jobs in every status, newest first (11.6)."""
    return await jobs.list_jobs(session=session, page=PageRequest(limit=limit, cursor=cursor))


@router.get("/{job_id}", response_model=JobReferrerRead, responses=_errors)
async def read_job(
    job_id: uuid.UUID,
    session: Session = Depends(referrer_only),  # noqa: B008
    jobs: ReferrerJobService = Depends(get_referrer_job_service),  # noqa: B008
) -> JobReferrerRead:
    return await jobs.read(session=session, job_id=job_id)


@router.patch("/{job_id}", response_model=JobReferrerRead, responses=_errors)
async def edit_job(
    job_id: uuid.UUID,
    body: JobPatchIn,
    session: Session = Depends(referrer_only),  # noqa: B008
    jobs: ReferrerJobService = Depends(get_referrer_job_service),  # noqa: B008
) -> JobReferrerRead:
    return await jobs.patch(session=session, job_id=job_id, body=body)


@router.post("/{job_id}/status", response_model=JobReferrerRead, responses=_errors)
async def change_status(
    job_id: uuid.UUID,
    body: JobStatusChangeIn,
    session: Session = Depends(referrer_only),  # noqa: B008
    jobs: ReferrerJobService = Depends(get_referrer_job_service),  # noqa: B008
) -> JobReferrerRead:
    return await jobs.change_status(session=session, job_id=job_id, target=body.status)


@router.get("/{job_id}/history", response_model=list[JobStatusHistoryEntry], responses=_errors)
async def job_history(
    job_id: uuid.UUID,
    session: Session = Depends(referrer_only),  # noqa: B008
    jobs: ReferrerJobService = Depends(get_referrer_job_service),  # noqa: B008
) -> list[JobStatusHistoryEntry]:
    return await jobs.history(session=session, job_id=job_id)
