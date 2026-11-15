"""Referral_Count: applications on a job that ever reached Submitted (Requirement 11).

One grouped query over ``submission_marker_at IS NOT NULL``. The marker is never
cleared, so a count never decreases (11.11); the unique (candidate, job) pair
counts each Candidate at most once (11.4). Answering calls no other service (13.9).
"""

import uuid
from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.application import Application


class ReferralCountService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def counts(self, job_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, int]:
        """One entry per requested id; a job with no submitted application is 0 (11.2)."""
        unique = list(dict.fromkeys(job_ids))
        counts = dict.fromkeys(unique, 0)
        if not unique:
            return counts
        rows = await self._db.execute(
            select(Application.job_id, func.count())
            .where(Application.job_id.in_(unique), Application.submission_marker_at.is_not(None))
            .group_by(Application.job_id)
        )
        for job_id, count in rows.all():
            counts[job_id] = int(count)
        return counts
