"""Candidate job browsing endpoints (referrers-and-jobs Requirement 15).

Router-level ``Candidate`` check; CandidateJobService re-checks the role and asks
candidate-service, with the caller's own credential, whether the caller is
Approved_Active. No ``status``, ``is_open`` or ``posted_by`` parameter exists, so
nothing can widen the open-only scope (16.5).
"""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_bearer_token, get_candidate_job_service, require_role
from app.models.enums import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    EmploymentType,
    JobSource,
    Seniority,
)
from app.schemas.common import Page
from app.schemas.errors import ErrorResponse
from app.schemas.job_candidate import JobCandidateRead
from app.services.candidate_jobs import CandidateJobService
from app.services.job_queries import MAX_QUERY_LENGTH, JobFilters, PageRequest
from app.services.session import Role, Session

router = APIRouter()

_errors: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (401, 403, 404, 422, 503)
}

candidate_only = require_role(Role.CANDIDATE)


@router.get("", response_model=Page[JobCandidateRead], responses=_errors)
async def list_jobs(
    source: JobSource | None = None,
    employment_type: EmploymentType | None = None,
    seniority: Seniority | None = None,
    is_remote: bool | None = None,
    q: str | None = Query(default=None, max_length=MAX_QUERY_LENGTH),
    limit: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    cursor: str | None = None,
    session: Session = Depends(candidate_only),  # noqa: B008
    token: str = Depends(get_bearer_token),
    jobs: CandidateJobService = Depends(get_candidate_job_service),  # noqa: B008
) -> Page[JobCandidateRead]:
    """Open jobs only, newest first; 403 ``browsing_not_available`` unless Approved_Active."""
    return await jobs.list_jobs(
        session=session,
        credentials=token,
        filters=JobFilters(
            source=source,
            employment_type=employment_type,
            seniority=seniority,
            is_remote=is_remote,
            q=q,
        ),
        page=PageRequest(limit=limit, cursor=cursor),
    )


@router.get("/{job_id}", response_model=JobCandidateRead, responses=_errors)
async def read_job(
    job_id: uuid.UUID,
    session: Session = Depends(candidate_only),  # noqa: B008
    token: str = Depends(get_bearer_token),
    jobs: CandidateJobService = Depends(get_candidate_job_service),  # noqa: B008
) -> JobCandidateRead:
    """An open job; 404 when not open, 403 when browsing is not available (15.6)."""
    return await jobs.read(session=session, credentials=token, job_id=job_id)
