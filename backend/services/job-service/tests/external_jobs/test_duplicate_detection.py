"""Duplicate detection (external-job-feed 9.2; Requirements 12.2-12.4, 12.7, 27.4)."""

import uuid
from datetime import date
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import (
    DuplicateOtherKind,
    DuplicateStrength,
    EmploymentType,
    JobSource,
    JobStatus,
    Seniority,
)
from app.models.external_job import ExternalJob
from app.models.job import Job
from app.services.duplicate_detection import (
    DuplicateRecord,
    Thresholds,
    classify,
    find_duplicates,
)
from app.services.identity_dedupe import upsert_external_job
from tests.conftest import requires_db
from tests.external_jobs.builders import NOW, company_source_run, esj

T = Thresholds(strong=0.85, possible=0.5)
A = DuplicateRecord("Backend Engineer", "Haifa", "https://a.example.com/1", None)


def rec(
    title: str = "Backend Engineer",
    location: str = "Haifa",
    url: str = "https://b.example.com/9",
    apply: str | None = None,
) -> DuplicateRecord:
    return DuplicateRecord(title, location, url, apply)


@pytest.mark.parametrize(
    ("other", "similarity", "expected", "signals"),
    [
        (rec(), 0.9, DuplicateStrength.STRONG, ("title", "location", "description")),
        (
            rec(title="Other", location="Elsewhere", url="https://a.example.com/1/"),
            0.0,
            DuplicateStrength.STRONG,
            ("canonical_url",),
        ),
        (
            rec(title="Other", location="Elsewhere", apply="https://a.example.com/1"),
            0.0,
            DuplicateStrength.STRONG,
            ("apply_url",),
        ),
        (rec(), 0.6, DuplicateStrength.POSSIBLE, ("title", "location", "description")),
        (rec(location="Tel Aviv"), 0.7, DuplicateStrength.POSSIBLE, ("title", "description")),
        (rec(), 0.1, DuplicateStrength.POSSIBLE, ("title", "location")),
        (rec(location="Tel Aviv"), 0.1, None, ()),
        (rec(title="Data Analyst"), 0.2, None, ()),
    ],
)
def test_signal_combinations(
    other: DuplicateRecord,
    similarity: float,
    expected: DuplicateStrength | None,
    signals: tuple[str, ...],
) -> None:
    assert classify(A, other, similarity, T) == (expected, signals)


@pytest.mark.parametrize("similarity", [0.0, 0.5, 0.85, 1.0])
def test_classification_is_deterministic_and_order_independent(similarity: float) -> None:
    b = rec(location=" haifa ")
    first = classify(A, b, similarity, T)
    assert all(classify(A, b, similarity, T) == first for _ in range(5))
    assert classify(b, A, similarity, T) == first


@pytest.mark.integration
@requires_db
async def test_uncertain_case_flags_and_keeps_both_records(db_session: AsyncSession) -> None:
    company, source_a, run = await company_source_run(db_session, name="Acme")
    _, source_b, _ = await company_source_run(db_session, name="Acme copy")
    source_b.external_company_id = company.id
    await db_session.flush()
    common: dict[str, Any] = {
        "company_id": company.id,
        "company_display_name": "Acme",
        "run_id": run.id,
        "now": NOW,
        "max_content_bytes": 200_000,
    }
    mine = await upsert_external_job(
        db_session,
        source_id=source_a.id,
        job=esj("1", content="Build APIs in Python for logistics."),
        **common,
    )
    theirs = await upsert_external_job(
        db_session,
        source_id=source_b.id,
        job=esj("77", location="Tel Aviv", content="Build APIs in Python for logistics."),
        **common,
    )
    job = Job(
        id=uuid.uuid4(),
        title="Backend Engineer",
        company_name=" acme ",
        location="Haifa",
        is_remote=False,
        employment_type=EmploymentType.FULL_TIME,
        seniority=Seniority.MID,
        description="Something unrelated entirely",
        application_link="https://elsewhere.example.com/x",
        source=JobSource.HL_POSTED,
        posted_by=uuid.uuid4(),
        expiry_date=date(2027, 1, 1),
        status=JobStatus.OPEN,
        revision=1,
        created_at=NOW,
        updated_at=NOW,
    )
    db_session.add(job)
    await db_session.flush()
    before = {
        (j.id, j.presence, j.linked_job_id)
        for j in (await db_session.scalars(select(ExternalJob))).all()
    }

    async def run_once() -> list[
        tuple[DuplicateStrength, DuplicateOtherKind, uuid.UUID, tuple[str, ...]]
    ]:
        matches = await find_duplicates(
            db_session,
            company_id=company.id,
            company_display_name="Acme",
            source_id=source_a.id,
            record=DuplicateRecord(
                "Backend Engineer",
                "Haifa",
                mine.version.canonical_source_url if mine.version else None,
                None,
            ),
            description="Build APIs in Python for logistics.",
            exclude_external_job_id=mine.job.id,
            thresholds=T,
        )
        return [(m.strength, m.other_kind, m.other_id, m.signals) for m in matches]

    first = await run_once()
    assert (
        DuplicateStrength.POSSIBLE,
        DuplicateOtherKind.EXTERNAL_JOB,
        theirs.job.id,
        ("title", "description"),
    ) in first
    assert (
        DuplicateStrength.POSSIBLE,
        DuplicateOtherKind.JOB,
        job.id,
        ("title", "location"),
    ) in first
    assert await run_once() == first
    after = {
        (j.id, j.presence, j.linked_job_id)
        for j in (await db_session.scalars(select(ExternalJob))).all()
    }
    assert before == after
    assert (await db_session.get(Job, job.id)) is not None
