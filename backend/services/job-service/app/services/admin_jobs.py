"""HL_Admin job management (referrers-and-jobs Requirements 10, 14)."""

import logging
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.identity import IdentityClient, IdentityUnavailableError
from app.core.clock import Clock, utc_today, utcnow
from app.models.enums import JobSource, JobStatus
from app.models.job import Job
from app.schemas.common import Page
from app.schemas.job_admin import (
    JobAdminDetail,
    JobAdminListItem,
    JobStatusHistoryEntry,
    ReferrerSummary,
)
from app.schemas.job_input import JobCreateIn, JobPatchIn
from app.services.errors import Forbidden
from app.services.external_linkage import external_linkage
from app.services.job_queries import JobFilters, JobQueryService, PageRequest
from app.services.job_rules import JobScope
from app.services.job_transitions import ActorKind
from app.services.jobs import Actor, JobService
from app.services.session import ReferrerStanding, Role, Session

logger = logging.getLogger(__name__)


class AdminJobService:
    def __init__(self, db: AsyncSession, identity: IdentityClient, clock: Clock = utcnow) -> None:
        self._db = db
        self._identity = identity
        self._clock = clock
        self._jobs = JobService(db, clock)
        self._queries = JobQueryService(db)

    async def create(self, *, session: Session, body: JobCreateIn) -> JobAdminDetail:
        scope = self._authorize(session)
        job = await self._jobs.create(
            actor=self._actor(session), source=JobSource.HL_POSTED, body=body
        )
        return await self._detail(job, scope)

    async def list_jobs(
        self, *, session: Session, filters: JobFilters, page: PageRequest
    ) -> Page[JobAdminListItem]:
        scope = self._authorize(session)
        narrowed = JobFilters(source=filters.source, status=filters.status, q=filters.q)
        result = await self._queries.list_jobs(scope=scope, filters=narrowed, page=page)
        standings = await self._referrer_standings(result.items)
        items = []
        for job in result.items:
            standing = standings.get(job.posted_by) if job.source is JobSource.REFERRAL else None
            referrer = (
                ReferrerSummary(full_name=standing.full_name, company_name=standing.company_name)
                if standing is not None
                else None
            )
            items.append(JobAdminListItem.from_job(job, today=scope.today, referrer=referrer))
        return Page[JobAdminListItem](items=items, next_cursor=result.next_cursor)

    async def read(self, *, session: Session, job_id: uuid.UUID) -> JobAdminDetail:
        scope = self._authorize(session)
        return await self._detail(await self._queries.read(scope=scope, job_id=job_id), scope)

    async def patch(
        self, *, session: Session, job_id: uuid.UUID, body: JobPatchIn
    ) -> JobAdminDetail:
        scope = self._authorize(session)
        job = await self._jobs.patch(
            actor=self._actor(session), scope=scope, job_id=job_id, body=body
        )
        return await self._detail(job, scope)

    async def change_status(
        self, *, session: Session, job_id: uuid.UUID, target: JobStatus
    ) -> JobAdminDetail:
        scope = self._authorize(session)
        job = await self._jobs.change_status(
            actor=self._actor(session), scope=scope, job_id=job_id, target=target
        )
        return await self._detail(job, scope)

    async def history(self, *, session: Session, job_id: uuid.UUID) -> list[JobStatusHistoryEntry]:
        scope = self._authorize(session)
        rows = await self._jobs.history(scope=scope, job_id=job_id)
        return [JobStatusHistoryEntry.from_row(row) for row in rows]

    def _authorize(self, session: Session) -> JobScope:
        if session.role is not Role.HL_ADMIN:
            raise Forbidden()
        return JobScope(today=utc_today(self._clock))

    @staticmethod
    def _actor(session: Session) -> Actor:
        return Actor(account_id=session.account_id, kind=ActorKind.HL_ADMIN)

    async def _detail(self, job: Job, scope: JobScope) -> JobAdminDetail:
        history = await self._jobs.history(scope=scope, job_id=job.id)
        return JobAdminDetail.from_job(
            job,
            today=scope.today,
            history=history,
            external_linkage=await external_linkage(self._db, job.id),
        )

    async def _referrer_standings(self, jobs: list[Job]) -> dict[uuid.UUID, ReferrerStanding]:
        """One batch call for the page's distinct Referral posters; degrades to no names."""
        posters = list(dict.fromkeys(j.posted_by for j in jobs if j.source is JobSource.REFERRAL))
        if not posters:
            return {}
        try:
            return await self._identity.get_standings(posters)
        except IdentityUnavailableError:
            logger.info("referrer names unavailable for the admin job list")
            return {}
