"""Applied_Jobs: the jobs each account has an application on (job-alerts 1.4).

ai-matching-service asks before an alert so it never suggests a job the
Candidate already applied to. Every status counts, Stale and closed included:
any application row means "applied". One query; answering calls no other
service.
"""

import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.application import Application


class AppliedJobsService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def applied(self, account_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, list[uuid.UUID]]:
        """One entry per requested id; an account with no application is ``[]``."""
        unique = list(dict.fromkeys(account_ids))
        applied: dict[uuid.UUID, list[uuid.UUID]] = {account: [] for account in unique}
        if not unique:
            return applied
        rows = await self._db.execute(
            select(Application.candidate_account_id, Application.job_id)
            .where(Application.candidate_account_id.in_(unique))
            .order_by(Application.candidate_account_id, Application.job_id)
        )
        for account_id, job_id in rows.all():
            applied[account_id].append(job_id)
        return applied
