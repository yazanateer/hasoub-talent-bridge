"""Public job reads for Visitors (public-job-board 1, 2, 4).

No session and no peer call: anyone may read Open_Jobs. The scope is the same
open-only scope approved Candidates browse with, so the public list and the
candidate list can never disagree about what is open (1.4). Only the
Public_Job_Fields leave this service (4.1, 4.2).
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import ColumnElement
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock, utc_today, utcnow
from app.models.enums import Seniority
from app.models.job import Job
from app.schemas.common import Page
from app.schemas.job_public import JobPublicListItem, JobPublicRead
from app.services.errors import JobNotOpen, NotFound, ValidationFailed
from app.services.job_queries import (
    MAX_QUERY_LENGTH,
    JobFilters,
    JobQueryService,
    PageRequest,
    escape_like,
)
from app.services.job_rules import JobScope


@dataclass(frozen=True)
class PublicJobFilters:
    """The only filters a Visitor has; nothing can widen the open-only scope (4.4)."""

    q: str | None = None
    location: str | None = None
    is_remote: bool | None = None
    seniority: Seniority | None = None


def location_clause(location: str | None) -> ColumnElement[bool] | None:
    """Case-insensitive "contains" on the job's location; None when not filtering."""
    if location is None or not location.strip():
        return None
    text = location.strip()
    if len(text) > MAX_QUERY_LENGTH:
        raise ValidationFailed(["location"], f"The location must be at most {MAX_QUERY_LENGTH}.")
    return Job.location.ilike(f"%{escape_like(text)}%", escape="\\")


class PublicJobService:
    def __init__(self, db: AsyncSession, clock: Clock = utcnow) -> None:
        self._clock = clock
        self._queries = JobQueryService(db)

    def _scope(self) -> JobScope:
        return JobScope(open_only=True, today=utc_today(self._clock))

    async def list_jobs(
        self, *, filters: PublicJobFilters, page: PageRequest
    ) -> Page[JobPublicListItem]:
        narrowed = JobFilters(seniority=filters.seniority, is_remote=filters.is_remote, q=filters.q)
        extra = location_clause(filters.location)
        result = await self._queries.list_jobs(
            scope=self._scope(),
            filters=narrowed,
            page=page,
            extra=[extra] if extra is not None else (),
        )
        return Page[JobPublicListItem](
            items=[JobPublicListItem.from_job(job) for job in result.items],
            next_cursor=result.next_cursor,
        )

    async def read(self, *, job_id: uuid.UUID) -> JobPublicRead:
        """One Open_Job; ``job_not_open`` for paused, closed, expired or unknown (2.4)."""
        try:
            job = await self._queries.read(scope=self._scope(), job_id=job_id)
        except NotFound as exc:
            raise JobNotOpen() from exc
        return JobPublicRead.from_job(job)
