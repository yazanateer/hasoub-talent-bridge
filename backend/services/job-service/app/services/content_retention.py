"""Source-content retention (external-job-feed Requirements 8.5, 8.6).

Once an External_Job has been ``Rejected`` (its current version's Review_Status) or
``Expired`` (its Presence) for longer than the retention period, the stored
``source_content`` of its versions is set to null; every other column, the
Normalized_Job, the Provenance and all history stay (8.5). The content of a
version that is the basis of an existing Linked_Job, an ``Approved`` version of
an External_Job whose Linked_Job exists, is never deleted (8.6).
"""

from datetime import datetime, timedelta

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import Presence, ReviewStatus
from app.models.external_job import ExternalJob
from app.models.external_job_history import (
    ExternalJobPresenceHistory,
    ExternalJobReviewHistory,
)
from app.models.external_job_version import ExternalJobVersion
from app.models.job import Job
from app.services.identity_dedupe import current_version


async def _since_expired(db: AsyncSession, job: ExternalJob) -> datetime | None:
    if job.presence is not Presence.EXPIRED:
        return None
    return await db.scalar(
        select(func.max(ExternalJobPresenceHistory.created_at)).where(
            ExternalJobPresenceHistory.external_job_id == job.id,
            ExternalJobPresenceHistory.to_presence == Presence.EXPIRED,
        )
    )


async def _since_rejected(db: AsyncSession, job: ExternalJob) -> datetime | None:
    version = await current_version(db, job.id)
    if version is None or version.review_status is not ReviewStatus.REJECTED:
        return None
    return await db.scalar(
        select(func.max(ExternalJobReviewHistory.created_at)).where(
            ExternalJobReviewHistory.external_job_version_id == version.id,
            ExternalJobReviewHistory.to_status == ReviewStatus.REJECTED,
        )
    )


async def sweep_source_content(db: AsyncSession, *, now: datetime, retention_days: int) -> int:
    """Delete expired source content in ``db``'s transaction; returns versions cleared."""
    cutoff = now - timedelta(days=retention_days)
    candidates = (
        await db.scalars(
            select(ExternalJob)
            .where(
                ExternalJob.id.in_(
                    select(ExternalJobVersion.external_job_id).where(
                        ExternalJobVersion.source_content.is_not(None)
                    )
                ),
                or_(
                    ExternalJob.presence == Presence.EXPIRED,
                    ExternalJob.id.in_(
                        select(ExternalJobVersion.external_job_id).where(
                            ExternalJobVersion.review_status == ReviewStatus.REJECTED
                        )
                    ),
                ),
            )
            .order_by(ExternalJob.id)
        )
    ).all()
    cleared = 0
    for job in candidates:
        moments = [m for m in (await _since_expired(db, job), await _since_rejected(db, job)) if m]
        if not moments or min(moments) > cutoff:
            continue
        keep_approved = job.linked_job_id is not None and (
            await db.get(Job, job.linked_job_id) is not None
        )
        condition = and_(
            ExternalJobVersion.external_job_id == job.id,
            ExternalJobVersion.source_content.is_not(None),
        )
        if keep_approved:
            condition = and_(condition, ExternalJobVersion.review_status != ReviewStatus.APPROVED)
        result = await db.execute(
            update(ExternalJobVersion)
            .where(condition)
            .values(source_content=None)
            .execution_options(synchronize_session="fetch")
        )
        cleared += int(getattr(result, "rowcount", 0) or 0)
    await db.flush()
    return cleared
