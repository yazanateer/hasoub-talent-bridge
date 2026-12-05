"""Identity, hashing and the upsert (external-job-feed 8.2; Requirements 8.3, 9.1, 9.2,
9.5, 9.8, 27.4, 27.5)."""

import asyncio
import os
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.models.external_job import ExternalJob
from app.models.external_job_version import ExternalJobVersion
from app.services.identity_dedupe import (
    UpsertOutcome,
    compute_identity_key,
    content_hash,
    normalize_url,
    sanitize_source_content,
    upsert_external_job,
)
from tests.conftest import requires_db
from tests.external_jobs.builders import NOW, company_source_run, esj

MAX = 200_000


def test_identity_prefers_the_provider_job_id() -> None:
    a = esj("42", title="A", url="https://x.example.com/1")
    b = esj("42", title="Completely different", url="https://x.example.com/2")
    assert compute_identity_key(a, company_display_name="Acme") == "id:42"
    assert compute_identity_key(a, company_display_name="Acme") == compute_identity_key(
        b, company_display_name="Other"
    )


def test_identity_falls_back_to_the_normalized_url() -> None:
    a = esj(None, url="HTTPS://Jobs.Example.com:443/acme/7/?utm_source=x&b=2&a=1#apply")
    b = esj(None, title="Other title", url="https://jobs.example.com/acme/7?a=1&b=2")
    key = compute_identity_key(a, company_display_name="Acme")
    assert key == "url:https://jobs.example.com/acme/7?a=1&b=2"
    assert key == compute_identity_key(b, company_display_name="Acme")


def test_identity_falls_back_to_a_digest_without_a_usable_url() -> None:
    a = esj(None, title="Backend  Engineer", location="Haifa", url="not a url")
    b = esj(None, title="backend engineer", location=" haifa ", url="also not")
    c = esj(None, title="Frontend Engineer", location="Haifa", url="not a url")
    key = compute_identity_key(a, company_display_name="Acme")
    assert key.startswith("digest:")
    assert key == compute_identity_key(b, company_display_name="ACME")
    assert key != compute_identity_key(c, company_display_name="Acme")


def test_identity_key_fits_the_column() -> None:
    long_url = "https://jobs.example.com/" + "a" * 2000
    assert len(compute_identity_key(esj(None, url=long_url), company_display_name="A")) <= 512
    assert len(compute_identity_key(esj("9" * 600), company_display_name="A")) <= 512


def test_markup_removal_keeps_the_rest() -> None:
    raw = (
        '<p onclick="steal()">Hi</p><script>alert(1)</script><a href="javascript:x()">a</a>'
        "<style>p{}</style><iframe src=x></iframe><b>bold</b>"
    )
    clean = sanitize_source_content(raw, max_bytes=MAX)
    assert not clean.truncated
    for gone in ("<script", "alert(1)", "onclick", "javascript:", "<style", "<iframe"):
        assert gone not in clean.content.lower()
    assert "<p>Hi</p>" in clean.content and "<b>bold</b>" in clean.content


def test_truncation_is_flagged_and_keeps_whole_characters() -> None:
    clean = sanitize_source_content("א" * 100, max_bytes=51)
    assert clean.truncated
    assert clean.content == "א" * 25
    assert len(clean.content.encode("utf-8")) <= 51


def test_content_hash_ignores_whitespace_and_provider_dates() -> None:
    a = esj("1", content="A  job\n\nwith text")
    b = esj("1", content="A job with text")._replace(updated_at=NOW.date())
    c = esj("1", content="A job with other text")
    ha = content_hash(a, sanitize_source_content(a.source_content, max_bytes=MAX))
    hb = content_hash(b, sanitize_source_content(b.source_content, max_bytes=MAX))
    hc = content_hash(c, sanitize_source_content(c.source_content, max_bytes=MAX))
    assert ha == hb != hc


def test_normalize_url_drops_default_port_and_fragment() -> None:
    assert normalize_url("http://Ex.com:80/a/#x") == "http://ex.com/a"
    assert normalize_url("https://ex.com:8443/a") == "https://ex.com:8443/a"


@pytest.mark.integration
@requires_db
async def test_upsert_new_unchanged_changed(db_session: AsyncSession) -> None:
    company, source, run = await company_source_run(db_session)
    args: dict[str, Any] = {
        "source_id": source.id,
        "company_id": company.id,
        "company_display_name": company.display_name,
        "run_id": run.id,
        "now": NOW,
        "max_content_bytes": MAX,
    }
    first = await upsert_external_job(db_session, job=esj("1"), **args)
    assert first.outcome is UpsertOutcome.NEW and first.version is not None
    again = await upsert_external_job(db_session, job=esj("1"), **args)
    assert again.outcome is UpsertOutcome.UNCHANGED
    assert again.job.id == first.job.id and again.version is first.version
    changed = await upsert_external_job(
        db_session, job=esj("1", content="Backend Engineer\nPart-time now."), **args
    )
    assert changed.outcome is UpsertOutcome.CHANGED
    assert changed.previous is not None and changed.previous.id == first.version.id
    jobs = await db_session.scalar(
        select(func.count())
        .select_from(ExternalJob)
        .where(ExternalJob.external_source_id == source.id)
    )
    versions = await db_session.scalar(
        select(func.count())
        .select_from(ExternalJobVersion)
        .where(ExternalJobVersion.external_job_id == first.job.id)
    )
    assert (jobs, versions) == (1, 2)


@pytest.mark.integration
@requires_db
async def test_retention_deleted_content_counts_as_changed(db_session: AsyncSession) -> None:
    company, source, run = await company_source_run(db_session)
    args: dict[str, Any] = {
        "source_id": source.id,
        "company_id": company.id,
        "company_display_name": company.display_name,
        "run_id": run.id,
        "now": NOW,
        "max_content_bytes": MAX,
    }
    first = await upsert_external_job(db_session, job=esj("1"), **args)
    assert first.version is not None
    first.version.source_content = None
    await db_session.flush()
    again = await upsert_external_job(db_session, job=esj("1"), **args)
    assert again.outcome is UpsertOutcome.CHANGED


@pytest.mark.integration
@requires_db
async def test_overlapping_upserts_leave_one_row() -> None:
    """Two sessions racing on one identity: the unique rule and ON CONFLICT give one row,
    and neither write fails (9.8)."""
    engine = create_async_engine(os.environ["DATABASE_URL"])
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with sessions() as setup:
            company, source, run = await company_source_run(setup)
            await setup.commit()

        async def write() -> UpsertOutcome:
            async with sessions() as db:
                result = await upsert_external_job(
                    db,
                    source_id=source.id,
                    company_id=company.id,
                    company_display_name="Acme",
                    job=esj("race"),
                    run_id=run.id,
                    now=NOW,
                    max_content_bytes=MAX,
                )
                await asyncio.sleep(0.05)
                await db.commit()
                return result.outcome

        outcomes = await asyncio.gather(write(), write())
        assert sorted(outcomes) == sorted([UpsertOutcome.NEW, UpsertOutcome.UNCHANGED])
        async with sessions() as check:
            count = await check.scalar(
                select(func.count())
                .select_from(ExternalJob)
                .where(ExternalJob.external_source_id == source.id)
            )
            assert count == 1
    finally:
        async with sessions() as cleanup, cleanup.begin():
            from sqlalchemy import delete

            from app.models.external_company import ExternalCompany
            from app.models.external_source import ExternalSource
            from app.models.ingestion_run import IngestionRun

            jobs = select(ExternalJob.id).where(ExternalJob.external_source_id == source.id)
            await cleanup.execute(
                delete(ExternalJobVersion).where(ExternalJobVersion.external_job_id.in_(jobs))
            )
            await cleanup.execute(
                delete(ExternalJob).where(ExternalJob.external_source_id == source.id)
            )
            await cleanup.execute(delete(ExternalSource).where(ExternalSource.id == source.id))
            await cleanup.execute(delete(ExternalCompany).where(ExternalCompany.id == company.id))
            await cleanup.execute(delete(IngestionRun).where(IngestionRun.id == run.id))
        await engine.dispose()
