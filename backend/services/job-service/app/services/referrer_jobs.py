"""The only entry point for Referrer job calls (referrers-and-jobs Requirements 6, 11, 13).

Every method first re-checks the role and then the caller's Referrer_Standing
through identity-service, so a code path that skips the router still cannot act
for an unapproved Referrer (6.6). The standing is fetched on every call and never
cached (6.4). Reads are gated too (design D5).
"""

import asyncio
import logging
import uuid
from collections.abc import Mapping, Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.identity import IdentityClient, IdentityUnavailableError, ReferrerNotFoundError
from app.clients.referral_counts import ReferralCountSource
from app.core.clock import Clock, utc_today, utcnow
from app.models.enums import JobSource, JobStatus
from app.models.job import Job
from app.schemas.common import Page
from app.schemas.job_admin import JobStatusHistoryEntry
from app.schemas.job_input import JobCreateIn, JobPatchIn
from app.schemas.job_referrer import JobReferrerRead
from app.services.errors import Forbidden
from app.services.job_access import (
    StandingOutcome,
    StandingUnavailable,
    enforce,
    referral_count_view,
    referral_write_gate,
    standing_outcome,
)
from app.services.job_queries import JobFilters, JobQueryService, PageRequest
from app.services.job_rules import JobScope
from app.services.job_transitions import ActorKind
from app.services.jobs import Actor, JobService
from app.services.session import Role, Session

logger = logging.getLogger(__name__)


class ReferrerJobService:
    def __init__(
        self,
        db: AsyncSession,
        identity: IdentityClient,
        counts: ReferralCountSource,
        clock: Clock = utcnow,
        *,
        count_timeout_seconds: float = 3.0,
    ) -> None:
        self._identity = identity
        self._counts = counts
        self._clock = clock
        self._count_timeout = count_timeout_seconds
        self._jobs = JobService(db, clock)
        self._queries = JobQueryService(db)

    async def create(self, *, session: Session, body: JobCreateIn) -> JobReferrerRead:
        scope = await self._authorize(session)
        job = await self._jobs.create(
            actor=self._actor(session), source=JobSource.REFERRAL, body=body
        )
        return (await self._views([job], scope))[0]

    async def list_jobs(self, *, session: Session, page: PageRequest) -> Page[JobReferrerRead]:
        """Own Referral jobs in every status, newest first (11.6). No filter can widen it."""
        scope = await self._authorize(session)
        result = await self._queries.list_jobs(scope=scope, filters=JobFilters(), page=page)
        return Page[JobReferrerRead](
            items=await self._views(result.items, scope), next_cursor=result.next_cursor
        )

    async def read(self, *, session: Session, job_id: uuid.UUID) -> JobReferrerRead:
        scope = await self._authorize(session)
        job = await self._queries.read(scope=scope, job_id=job_id)
        return (await self._views([job], scope))[0]

    async def patch(
        self, *, session: Session, job_id: uuid.UUID, body: JobPatchIn
    ) -> JobReferrerRead:
        scope = await self._authorize(session)
        job = await self._jobs.patch(
            actor=self._actor(session), scope=scope, job_id=job_id, body=body
        )
        return (await self._views([job], scope))[0]

    async def change_status(
        self, *, session: Session, job_id: uuid.UUID, target: JobStatus
    ) -> JobReferrerRead:
        scope = await self._authorize(session)
        job = await self._jobs.change_status(
            actor=self._actor(session), scope=scope, job_id=job_id, target=target
        )
        return (await self._views([job], scope))[0]

    async def history(self, *, session: Session, job_id: uuid.UUID) -> list[JobStatusHistoryEntry]:
        scope = await self._authorize(session)
        rows = await self._jobs.history(scope=scope, job_id=job_id)
        return [JobStatusHistoryEntry.from_row(row) for row in rows]

    async def _authorize(self, session: Session) -> JobScope:
        """Role, then approval; returns the Referrer's row-level scope."""
        if session.role is not Role.REFERRER:
            raise Forbidden()
        enforce(referral_write_gate(await self._standing(session.account_id)))
        return JobScope(
            posted_by=session.account_id,
            source=JobSource.REFERRAL,
            today=utc_today(self._clock),
        )

    async def _standing(self, account_id: uuid.UUID) -> StandingOutcome:
        try:
            standing = await self._identity.get_standing(account_id)
        except ReferrerNotFoundError:
            # No longer a Referrer account: not approved.
            return standing_outcome(None)
        except IdentityUnavailableError:
            return StandingUnavailable()
        return standing_outcome(standing.approval_state)

    @staticmethod
    def _actor(session: Session) -> Actor:
        return Actor(account_id=session.account_id, kind=ActorKind.REFERRER_OWNER)

    async def _views(self, jobs: Sequence[Job], scope: JobScope) -> list[JobReferrerRead]:
        counts = await self._referral_counts([job.id for job in jobs])
        return [
            JobReferrerRead.from_job(
                job, today=scope.today, referral_count=referral_count_view(counts.get(job.id))
            )
            for job in jobs
        ]

    async def _referral_counts(self, job_ids: Sequence[uuid.UUID]) -> Mapping[uuid.UUID, object]:
        """One call per page, only for ids already in the Referrer's scope (13.5).

        Any failure degrades to "unavailable" and never fails the request (13.4).
        """
        if not job_ids:
            return {}
        try:
            return await asyncio.wait_for(
                self._counts.get_counts(list(job_ids)), timeout=self._count_timeout
            )
        except Exception:
            logger.info("referral counts unavailable for %d job(s)", len(job_ids))
            return {}
