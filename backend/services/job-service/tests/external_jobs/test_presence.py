"""Presence, Linked_Job upkeep and content retention (external-job-feed 11.4;
Requirements 8.5, 8.6, 14.1-14.3, 14.5-14.9, 27.4)."""

import uuid
from datetime import date, timedelta
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import (
    SYSTEM_ACTOR_ID,
    EmploymentType,
    JobReason,
    JobSource,
    JobStatus,
    NormalizationStatus,
    Presence,
    ReviewKind,
    ReviewStatus,
    Seniority,
)
from app.models.external_job import ExternalJob
from app.models.external_job_history import ExternalJobPresenceHistory, ExternalJobReviewHistory
from app.models.external_job_version import ExternalJobVersion
from app.models.job import Job
from app.models.job_status_history import JobStatusHistory
from app.services.content_retention import sweep_source_content
from app.services.identity_dedupe import UpsertOutcome, upsert_external_job
from app.services.material_change import ReviewOutcome, assign_review_state
from app.services.presence import apply_successful_read
from tests.conftest import requires_db
from tests.external_jobs.builders import NOW, company_source_run, esj
from tests.fakes import field, response_for

pytestmark = [pytest.mark.integration, requires_db]


class Feed:
    def __init__(self, db: AsyncSession, common: dict[str, Any], source_id: uuid.UUID) -> None:
        self.db = db
        self.common = common
        self.source_id = source_id
        self.now = NOW

    async def read(self, *jobs: Any, threshold: int = 2) -> Any:
        """One successful read returning ``jobs``; the clock moves a day first."""
        self.now += timedelta(days=1)
        seen = []
        for job in jobs:
            result = await upsert_external_job(self.db, job=job, now=self.now, **self.common)
            seen.append(result.job.id)
        return await apply_successful_read(
            self.db,
            source_id=self.source_id,
            seen_job_ids=seen,
            run_id=self.common["run_id"],
            now=self.now,
            missing_threshold=threshold,
            open_ended_expiry_days=30,
        )

    async def job(self, key: str = "id:1") -> ExternalJob:
        found = await self.db.scalar(
            select(ExternalJob)
            .where(
                ExternalJob.external_source_id == self.source_id,
                ExternalJob.provider_job_key == key,
            )
            .execution_options(populate_existing=True)
        )
        assert found is not None
        return found


@pytest.fixture
async def feed(db_session: AsyncSession) -> Feed:
    company, source, run = await company_source_run(db_session)
    common = {
        "source_id": source.id,
        "company_id": company.id,
        "company_display_name": company.display_name,
        "run_id": run.id,
        "max_content_bytes": 200_000,
    }
    return Feed(db_session, common, source.id)


async def _history(db: AsyncSession, job_id: uuid.UUID) -> list[tuple[Presence | None, Presence]]:
    rows = await db.scalars(
        select(ExternalJobPresenceHistory)
        .where(ExternalJobPresenceHistory.external_job_id == job_id)
        .order_by(ExternalJobPresenceHistory.id)
    )
    return [(r.from_presence, r.to_presence) for r in rows]


async def _normalize(db: AsyncSession, job: ExternalJob, **overrides: Any) -> ExternalJobVersion:
    version = await db.scalar(
        select(ExternalJobVersion)
        .where(ExternalJobVersion.external_job_id == job.id)
        .order_by(ExternalJobVersion.created_at.desc())
        .limit(1)
    )
    assert version is not None
    version.normalization_status = NormalizationStatus.NORMALIZED
    version.normalized_job = response_for("Backend Engineer", **overrides)
    await db.flush()
    return version


async def _approve_with_linked_job(
    db: AsyncSession, job: ExternalJob, version: ExternalJobVersion, expiry: date
) -> Job:
    linked = Job(
        id=uuid.uuid4(),
        title="Backend Engineer",
        company_name="Acme",
        location="Haifa",
        is_remote=False,
        employment_type=EmploymentType.FULL_TIME,
        seniority=Seniority.MID,
        description="Build APIs",
        application_link="https://jobs.example.com/acme/1",
        source=JobSource.HL_POSTED,
        posted_by=uuid.UUID(int=1),
        expiry_date=expiry,
        status=JobStatus.OPEN,
        revision=1,
        created_at=NOW,
        updated_at=NOW,
    )
    db.add(linked)
    await db.flush()
    db.add(
        ExternalJobReviewHistory(
            external_job_version_id=version.id,
            actor_id=uuid.UUID(int=1),
            from_status=ReviewStatus.PENDING_REVIEW,
            to_status=ReviewStatus.APPROVED,
            reason_code=None,
            note=None,
            changed_fields=None,
            created_at=NOW,
        )
    )
    version.review_status = ReviewStatus.APPROVED
    job.linked_job_id = linked.id
    await db.flush()
    return linked


async def test_missing_then_expired_at_the_threshold(feed: Feed) -> None:
    await feed.read(esj("1"), esj("2"))
    counts = await feed.read(esj("2"))
    job = await feed.job()
    assert (job.presence, job.missing_streak, counts.missing) == (Presence.MISSING, 1, 1)
    counts = await feed.read(esj("2"))
    job = await feed.job()
    assert (job.presence, counts.expired) == (Presence.EXPIRED, 1)
    assert await _history(feed.db, job.id) == [
        (Presence.LISTED, Presence.MISSING),
        (Presence.MISSING, Presence.EXPIRED),
    ]
    versions = await feed.db.scalars(
        select(ExternalJobVersion).where(ExternalJobVersion.external_job_id == job.id)
    )
    assert {v.presence for v in versions} == {Presence.EXPIRED}  # out of the Review_Queue


async def test_relisting_from_missing_changes_nothing_else(feed: Feed) -> None:
    await feed.read(esj("1"))
    await feed.read()
    before = await feed.db.scalar(select(func.count()).select_from(ExternalJobVersion))
    counts = await feed.read(esj("1"))
    job = await feed.job()
    assert (job.presence, job.missing_streak, counts.relisted) == (Presence.LISTED, 0, 1)
    assert await feed.db.scalar(select(func.count()).select_from(ExternalJobVersion)) == before


async def test_relisting_from_expired_with_new_content_is_a_new_review_item(feed: Feed) -> None:
    await feed.read(esj("1"))
    job = await feed.job()
    version = await _normalize(feed.db, job)
    await assign_review_state(feed.db, version, now=feed.now)
    await _approve_with_linked_job(feed.db, job, version, date(2027, 6, 1))
    await feed.read(threshold=1)
    assert (await feed.job()).presence is Presence.EXPIRED
    result = await upsert_external_job(
        feed.db, job=esj("1", content="Backend Engineer, reposted"), now=feed.now, **feed.common
    )
    assert result.outcome is UpsertOutcome.CHANGED and result.version is not None
    assert result.version.review_kind is ReviewKind.NEW
    await apply_successful_read(
        feed.db,
        source_id=feed.source_id,
        seen_job_ids=[result.job.id],
        run_id=feed.common["run_id"],
        now=feed.now,
        missing_threshold=1,
        open_ended_expiry_days=30,
    )
    assert (await feed.job()).presence is Presence.LISTED
    fresh = await _normalize(feed.db, result.job)
    assigned = await assign_review_state(feed.db, fresh, now=feed.now)
    assert assigned.outcome is ReviewOutcome.NEW
    assert fresh.review_status is ReviewStatus.PENDING_REVIEW


async def test_closing_date_passed_expires_at_the_next_run(feed: Feed) -> None:
    await feed.read(esj("1"))
    await _normalize(feed.db, await feed.job(), closing_date=field("2026-12-01"))
    counts = await feed.read(esj("1"))  # still listed, but the stated date has passed
    assert (await feed.job()).presence is Presence.EXPIRED and counts.expired == 1
    counts = await feed.read(esj("1"))
    assert (await feed.job()).presence is Presence.EXPIRED and counts.relisted == 0


async def test_expiry_closes_the_linked_job_with_the_system_actor(feed: Feed) -> None:
    await feed.read(esj("1"))
    job = await feed.job()
    version = await _normalize(feed.db, job)
    linked = await _approve_with_linked_job(feed.db, job, version, date(2027, 6, 1))
    counts = await feed.read(threshold=1)
    assert counts.linked_jobs_closed == 1
    await feed.db.refresh(linked)
    assert (linked.status, linked.closed_reason) == (JobStatus.CLOSED, JobReason.EXPIRED)
    history = await feed.db.scalar(
        select(JobStatusHistory).where(
            JobStatusHistory.job_id == linked.id, JobStatusHistory.to_status == JobStatus.CLOSED
        )
    )
    assert history is not None and history.actor_id == SYSTEM_ACTOR_ID
    assert await feed.db.get(Job, linked.id) is not None
    assert await feed.db.get(ExternalJobVersion, version.id) is not None


async def test_expiry_floor_extends_an_open_ended_linked_job(feed: Feed) -> None:
    await feed.read(esj("1"))
    job = await feed.job()
    version = await _normalize(feed.db, job, closing_date=field(None))
    linked = await _approve_with_linked_job(feed.db, job, version, (NOW + timedelta(days=5)).date())
    counts = await feed.read(esj("1"))
    await feed.db.refresh(linked)
    assert counts.linked_jobs_extended == 1
    assert linked.expiry_date == feed.now.date() + timedelta(days=30)
    first_floor = linked.expiry_date
    counts = await feed.read(esj("1"))
    await feed.db.refresh(linked)
    assert counts.linked_jobs_extended == 1  # one more day: floor moves one day
    assert linked.expiry_date == first_floor + timedelta(days=1)


async def test_expiry_floor_leaves_a_stated_closing_date_alone(feed: Feed) -> None:
    await feed.read(esj("1"))
    job = await feed.job()
    version = await _normalize(feed.db, job, closing_date=field("2027-03-01"))
    expiry = (NOW + timedelta(days=5)).date()
    linked = await _approve_with_linked_job(feed.db, job, version, expiry)
    counts = await feed.read(esj("1"))
    await feed.db.refresh(linked)
    assert counts.linked_jobs_extended == 0 and linked.expiry_date == expiry


async def test_retention_deletes_only_content_after_the_period(feed: Feed) -> None:
    await feed.read(esj("1"), esj("2"))
    await feed.read(esj("2"), threshold=1)  # job 1 Expired
    expired = await feed.job()
    keep = await feed.job("id:2")
    assert (
        await sweep_source_content(feed.db, now=feed.now + timedelta(days=179), retention_days=180)
        == 0
    )
    cleared = await sweep_source_content(
        feed.db, now=feed.now + timedelta(days=181), retention_days=180
    )
    assert cleared == 1
    rows = (
        await feed.db.scalars(
            select(ExternalJobVersion)
            .where(ExternalJobVersion.external_job_id.in_([expired.id, keep.id]))
            .execution_options(populate_existing=True)
        )
    ).all()
    by_job = {v.external_job_id: v for v in rows}
    assert by_job[expired.id].source_content is None
    assert by_job[expired.id].title == "Backend Engineer" and by_job[expired.id].content_hash
    assert by_job[keep.id].source_content is not None


async def test_retention_keeps_the_basis_of_a_linked_job(feed: Feed) -> None:
    await feed.read(esj("1"))
    job = await feed.job()
    version = await _normalize(feed.db, job)
    await _approve_with_linked_job(feed.db, job, version, date(2027, 6, 1))
    await feed.read(threshold=1)
    assert (
        await sweep_source_content(feed.db, now=feed.now + timedelta(days=400), retention_days=180)
        == 0
    )
    await feed.db.refresh(version)
    assert version.source_content is not None
