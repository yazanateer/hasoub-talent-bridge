"""Candidate job browsing (referrers-and-jobs Requirement 15).

Role first, then Browsing_Eligibility from candidate-service with the caller's own
credential, then the open-only scope. Eligibility is decided before existence, so
an ineligible Candidate cannot probe which job ids exist (403 before 404).
"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.candidate import CandidateClient
from app.core.clock import Clock, utc_today, utcnow
from app.schemas.common import Page
from app.schemas.job_candidate import JobCandidateRead
from app.services.errors import Forbidden
from app.services.job_access import browsing_gate, enforce
from app.services.job_queries import JobFilters, JobQueryService, PageRequest
from app.services.job_rules import JobScope
from app.services.session import Role, Session


class CandidateJobService:
    def __init__(self, db: AsyncSession, candidate: CandidateClient, clock: Clock = utcnow) -> None:
        self._candidate = candidate
        self._clock = clock
        self._queries = JobQueryService(db)

    async def list_jobs(
        self, *, session: Session, credentials: str, filters: JobFilters, page: PageRequest
    ) -> Page[JobCandidateRead]:
        scope = await self._authorize(session, credentials)
        # Only the browsing filters reach the query; never status, is_open or posted_by.
        narrowed = JobFilters(
            source=filters.source,
            employment_type=filters.employment_type,
            seniority=filters.seniority,
            is_remote=filters.is_remote,
            q=filters.q,
        )
        result = await self._queries.list_jobs(scope=scope, filters=narrowed, page=page)
        return Page[JobCandidateRead](
            items=[JobCandidateRead.from_job(job) for job in result.items],
            next_cursor=result.next_cursor,
        )

    async def read(
        self, *, session: Session, credentials: str, job_id: uuid.UUID
    ) -> JobCandidateRead:
        scope = await self._authorize(session, credentials)
        return JobCandidateRead.from_job(await self._queries.read(scope=scope, job_id=job_id))

    async def _authorize(self, session: Session, credentials: str) -> JobScope:
        if session.role is not Role.CANDIDATE:
            raise Forbidden()
        enforce(browsing_gate(await self._candidate.get_own_lifecycle(credentials)))
        return JobScope(open_only=True, today=utc_today(self._clock))
