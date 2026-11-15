"""Job_Read_Contract reads (referrers-and-jobs Requirement 12).

Unrestricted scope (the caller authenticated with the internal key) and no
outbound call of any kind (12.10).
"""

import uuid
from collections.abc import Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock, utc_today, utcnow
from app.models.enums import MAX_BATCH_IDS
from app.schemas.common import Page
from app.schemas.job_contract import JobContractBatchRead, JobContractRead
from app.services.errors import ValidationFailed
from app.services.job_queries import JobFilters, JobQueryService, PageRequest
from app.services.job_rules import JobScope


class ContractJobService:
    def __init__(self, db: AsyncSession, clock: Clock = utcnow) -> None:
        self._clock = clock
        self._queries = JobQueryService(db)

    def _scope(self) -> JobScope:
        return JobScope(today=utc_today(self._clock))

    async def read(self, *, job_id: uuid.UUID) -> JobContractRead:
        scope = self._scope()
        job = await self._queries.read(scope=scope, job_id=job_id)
        return JobContractRead.from_job(job, today=scope.today)

    async def batch(self, *, job_ids: Sequence[uuid.UUID]) -> JobContractBatchRead:
        """De-duplicated; ``items`` in request order, unknown ids in ``not_found``."""
        unique = list(dict.fromkeys(job_ids))
        if len(unique) > MAX_BATCH_IDS:
            raise ValidationFailed(["ids"], f"At most {MAX_BATCH_IDS} ids per request.")
        scope = self._scope()
        found = {job.id: job for job in await self._queries.read_many(scope=scope, job_ids=unique)}
        return JobContractBatchRead(
            items=[
                JobContractRead.from_job(found[i], today=scope.today) for i in unique if i in found
            ],
            not_found=[i for i in unique if i not in found],
        )

    async def list_jobs(self, *, filters: JobFilters, page: PageRequest) -> Page[JobContractRead]:
        scope = self._scope()
        narrowed = JobFilters(
            status=filters.status,
            source=filters.source,
            is_open=filters.is_open,
            posted_by=filters.posted_by,
        )
        result = await self._queries.list_jobs(scope=scope, filters=narrowed, page=page)
        return Page[JobContractRead](
            items=[JobContractRead.from_job(job, today=scope.today) for job in result.items],
            next_cursor=result.next_cursor,
        )
