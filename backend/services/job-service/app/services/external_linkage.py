"""Where a Linked_Job came from, for the HL_Admin job detail (external-job-feed 16.11,
16.12, 19.5).

Read only by ``AdminJobService``; no Candidate, Referrer, public or Job_Read_Contract
path calls it, so the linkage never leaves an HL_Admin response.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import ReviewStatus
from app.models.external_company import ExternalCompany
from app.models.external_job import ExternalJob
from app.models.external_job_version import ExternalJobVersion
from app.models.external_source import ExternalSource
from app.schemas.external_jobs import ExternalLinkageOut


async def external_linkage(db: AsyncSession, job_id: uuid.UUID) -> ExternalLinkageOut | None:
    """The linkage of ``job_id`` when it is a Linked_Job: the Canonical_Source_URL and
    Review_Item of its last approved version, its Provider and its External_Company."""
    row = (
        await db.execute(
            select(ExternalJob, ExternalSource.provider, ExternalCompany)
            .join(ExternalSource, ExternalSource.id == ExternalJob.external_source_id)
            .join(ExternalCompany, ExternalCompany.id == ExternalJob.external_company_id)
            .where(ExternalJob.linked_job_id == job_id)
            .order_by(ExternalJob.updated_at.desc(), ExternalJob.id)
            .limit(1)
        )
    ).first()
    if row is None:
        return None
    external_job, provider, company = row
    version = await db.scalar(
        select(ExternalJobVersion)
        .where(ExternalJobVersion.external_job_id == external_job.id)
        .order_by(
            (ExternalJobVersion.review_status == ReviewStatus.APPROVED).desc(),
            ExternalJobVersion.created_at.desc(),
            ExternalJobVersion.id.desc(),
        )
        .limit(1)
    )
    if version is None:
        return None
    return ExternalLinkageOut(
        canonical_source_url=version.canonical_source_url,
        review_item_id=version.id,
        provider=provider,
        external_company_id=company.id,
        external_company=company.display_name,
    )
