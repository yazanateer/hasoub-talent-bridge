"""Builders for the External_Job_Feed tests."""

import uuid
from datetime import UTC, date, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.base import ExternalSourceJob
from app.models.enums import IngestionTrigger, Provider
from app.models.external_company import ExternalCompany
from app.models.external_source import ExternalSource
from app.models.ingestion_run import IngestionRun

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def esj(
    provider_job_id: str | None = "1",
    *,
    title: str = "Backend Engineer",
    location: str = "Haifa",
    content: str = "Backend Engineer\nFull-time.\n\nRequirements\n- Python",
    url: str | None = None,
    apply_url: str | None = None,
    posted: date | None = None,
) -> ExternalSourceJob:
    return ExternalSourceJob(
        provider_job_id=provider_job_id,
        title=title,
        location_text=location,
        source_content=content,
        canonical_source_url=url or f"https://jobs.example.com/acme/{provider_job_id or 'x'}",
        apply_url=apply_url,
        posted_at=posted,
        updated_at=None,
    )


async def company_source_run(
    db: AsyncSession,
    *,
    name: str = "Acme",
    provider: Provider = Provider.FIXTURE,
    identifier: str | None = None,
    enabled: bool = True,
    now: datetime = NOW,
) -> tuple[ExternalCompany, ExternalSource, IngestionRun]:
    company = ExternalCompany(id=uuid.uuid4(), display_name=name, created_at=now, updated_at=now)
    source = ExternalSource(
        id=uuid.uuid4(),
        external_company_id=company.id,
        provider=provider,
        source_identifier=identifier or f"src-{uuid.uuid4().hex[:12]}",
        enabled=enabled,
        min_interval_hours=20,
        created_at=now,
        updated_at=now,
    )
    run = IngestionRun(id=uuid.uuid4(), trigger=IngestionTrigger.SCHEDULED, started_at=now)
    db.add_all([company, source, run])
    await db.flush()
    return company, source, run


async def review_item(
    db: AsyncSession,
    *,
    provider_job_id: str = "1",
    normalized: dict[str, object] | None = None,
    apply_url: str | None = "https://jobs.example.com/acme/1/apply",
    now: datetime = NOW,
    setup: tuple[ExternalCompany, ExternalSource, IngestionRun] | None = None,
    content: str = "Backend Engineer\nFull-time.\n\nRequirements\n- Python",
) -> "ExternalJobVersion":
    """A normalized External_Job_Version with its review state assigned."""
    from app.models.enums import NormalizationStatus
    from app.services.identity_dedupe import upsert_external_job
    from app.services.material_change import assign_review_state
    from tests.fakes import response_for

    company, source, run = setup or await company_source_run(db)
    result = await upsert_external_job(
        db,
        source_id=source.id,
        company_id=company.id,
        company_display_name=company.display_name,
        job=esj(provider_job_id, apply_url=apply_url, content=content),
        run_id=run.id,
        now=now,
        max_content_bytes=200_000,
    )
    version = result.version
    assert version is not None
    version.normalization_status = NormalizationStatus.NORMALIZED
    version.normalization_attempts = 1
    version.normalized_job = normalized or response_for("Backend Engineer")
    await db.flush()
    await assign_review_state(db, version, now=now)
    # In the test session a commit releases a savepoint; the outer transaction is still
    # rolled back after the test. A service's rollback then keeps this setup.
    await db.commit()
    return version


from app.models.external_job_version import ExternalJobVersion  # noqa: E402
