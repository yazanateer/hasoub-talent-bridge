"""Public job board routes (public-job-board 1, 2, 4).

No session is read and no cookie is set (NFR 2.1); an Authorization header, if
sent, is ignored. Each request counts against a per-address limit (4.5). No
``status``, ``source``, ``posted_by`` or ``is_open`` parameter exists, so nothing
can widen the open-only scope (4.4).
"""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response

from app.api.deps import get_public_job_service
from app.core.config import Settings, get_settings
from app.core.rate_limit import RateLimiter, client_address
from app.models.enums import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, Seniority
from app.schemas.common import Page
from app.schemas.errors import ErrorResponse
from app.schemas.job_public import JobPublicListItem, JobPublicRead
from app.services.errors import TooManyRequests
from app.services.job_queries import MAX_QUERY_LENGTH, PageRequest
from app.services.public_jobs import PublicJobFilters, PublicJobService

CACHE_CONTROL = "public, max-age=60"

_errors: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (404, 422, 429, 503)
}


def public_rate_limit(
    request: Request,
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> None:
    limiter: RateLimiter | None = getattr(request.app.state, "public_rate_limiter", None)
    if limiter is None:
        limiter = RateLimiter(settings.public_jobs_rate_limit_per_minute)
        request.app.state.public_rate_limiter = limiter
    key = client_address(
        request.client.host if request.client else None,
        request.headers.get("x-forwarded-for"),
        settings.public_jobs_trusted_proxy_hops,
    )
    wait = limiter.hit(key)
    if wait is not None:
        raise TooManyRequests(wait)


router = APIRouter(dependencies=[Depends(public_rate_limit)])


@router.get("", response_model=Page[JobPublicListItem], responses=_errors)
async def list_public_jobs(
    response: Response,
    q: str | None = Query(default=None, max_length=MAX_QUERY_LENGTH),
    location: str | None = Query(default=None, max_length=MAX_QUERY_LENGTH),
    is_remote: bool | None = None,
    seniority: Seniority | None = None,
    limit: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    cursor: str | None = None,
    jobs: PublicJobService = Depends(get_public_job_service),  # noqa: B008
) -> Page[JobPublicListItem]:
    """Open jobs, newest first, with the Public_Job_Fields of a card only."""
    response.headers["Cache-Control"] = CACHE_CONTROL
    return await jobs.list_jobs(
        filters=PublicJobFilters(q=q, location=location, is_remote=is_remote, seniority=seniority),
        page=PageRequest(limit=limit, cursor=cursor),
    )


@router.get("/{job_id}", response_model=JobPublicRead, responses=_errors)
async def read_public_job(
    job_id: uuid.UUID,
    response: Response,
    jobs: PublicJobService = Depends(get_public_job_service),  # noqa: B008
) -> JobPublicRead:
    """One open job; 404 ``job_not_open`` when paused, closed, expired or unknown."""
    response.headers["Cache-Control"] = CACHE_CONTROL
    return await jobs.read(job_id=job_id)
