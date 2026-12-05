"""Material change and review-state assignment (external-job-feed 10.2; Requirements
13.1, 13.2, 13.7, 13.8, 17.3, 17.4, 27.4)."""

import copy
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import (
    SYSTEM_ACTOR_ID,
    NormalizationStatus,
    RejectionReason,
    ReviewKind,
    ReviewStatus,
)
from app.models.external_job_history import ExternalJobReviewHistory
from app.models.external_job_version import ExternalJobVersion
from app.services.identity_dedupe import upsert_external_job
from app.services.material_change import (
    MATERIAL_FIELDS,
    ReviewOutcome,
    assign_review_state,
    changed_material_fields,
    is_material_change,
)
from tests.conftest import requires_db
from tests.external_jobs.builders import NOW, company_source_run, esj
from tests.fakes import field, response_for

BASE = response_for("Backend Engineer")


def changed(name: str) -> dict[str, Any]:
    after = copy.deepcopy(BASE)
    if name in ("requirements", "preferred_qualifications"):
        after[name] = [*after[name], field("Something new")]
    else:
        after[name] = field("Something else entirely")
    return after


@pytest.mark.parametrize("name", [f for f in MATERIAL_FIELDS if f != "apply_url"])
def test_each_material_field_alone_is_material(name: str) -> None:
    after = changed(name)
    assert changed_material_fields(BASE, after, before_apply_url="a", after_apply_url="a") == (
        name,
    )


def test_apply_url_alone_is_material() -> None:
    assert changed_material_fields(
        BASE,
        BASE,
        before_apply_url="https://a.example.com",
        after_apply_url="https://b.example.com",
    ) == ("apply_url",)


@pytest.mark.parametrize("name", ["company", "skills", "closing_date", "warnings"])
def test_other_fields_are_not_material(name: str) -> None:
    after = copy.deepcopy(BASE)
    after[name] = (
        [field("x")]
        if name in ("skills",)
        else (["w"] if name == "warnings" else field("2030-01-01"))
    )
    assert not is_material_change(BASE, after)


def test_whitespace_case_and_order_are_not_material() -> None:
    after = copy.deepcopy(BASE)
    after["title"] = field("  backend   ENGINEER ")
    after["requirements"] = list(reversed(after["requirements"]))
    assert not is_material_change(BASE, after)


Common = dict[str, Any]


async def _setup(db: AsyncSession) -> Common:
    company, source, run = await company_source_run(db)
    return {
        "source_id": source.id,
        "company_id": company.id,
        "company_display_name": company.display_name,
        "run_id": run.id,
        "max_content_bytes": 200_000,
    }


async def _version(
    db: AsyncSession,
    common: Common,
    n: int,
    normalized: dict[str, Any],
    *,
    apply: str | None = None,
) -> ExternalJobVersion:
    result = await upsert_external_job(
        db,
        job=esj("1", content=f"Backend Engineer v{n}", apply_url=apply),
        now=NOW + timedelta(minutes=n),
        **common,
    )
    version = result.version
    assert version is not None and version.id != (result.previous.id if result.previous else None)
    version.normalization_status = NormalizationStatus.NORMALIZED
    version.normalized_job = normalized
    await db.flush()
    return version


async def _decide(
    db: AsyncSession,
    version: ExternalJobVersion,
    status: ReviewStatus,
    reason: RejectionReason | None = None,
) -> None:
    db.add(
        ExternalJobReviewHistory(
            external_job_version_id=version.id,
            actor_id=SYSTEM_ACTOR_ID.__class__(int=7),
            from_status=version.review_status,
            to_status=status,
            reason_code=reason,
            note=None,
            changed_fields=None,
            created_at=NOW,
        )
    )
    version.review_status = status
    await db.flush()


@pytest.mark.integration
@requires_db
async def test_new_then_non_material_copies_approval(db_session: AsyncSession) -> None:
    common = await _setup(db_session)
    v1 = await _version(db_session, common, 1, BASE)
    first = await assign_review_state(db_session, v1, now=NOW)
    assert first.outcome is ReviewOutcome.NEW and first.is_review_item
    assert (v1.review_status, v1.review_kind) == (ReviewStatus.PENDING_REVIEW, ReviewKind.NEW)
    await _decide(db_session, v1, ReviewStatus.APPROVED)

    skills_only = copy.deepcopy(BASE)
    skills_only["skills"] = [field("Rust")]
    v2 = await _version(db_session, common, 2, skills_only)
    second = await assign_review_state(db_session, v2, now=NOW)
    assert second.outcome is ReviewOutcome.COPIED and not second.is_review_item
    assert (v2.review_status, v2.review_kind) == (ReviewStatus.APPROVED, None)


@pytest.mark.integration
@requires_db
async def test_closing_date_only_adds_no_review_item(db_session: AsyncSession) -> None:
    common = await _setup(db_session)
    v1 = await _version(db_session, common, 1, BASE)
    await assign_review_state(db_session, v1, now=NOW)
    await _decide(db_session, v1, ReviewStatus.APPROVED)
    later = copy.deepcopy(BASE)
    later["closing_date"] = field("2027-06-30")
    v2 = await _version(db_session, common, 2, later)
    result = await assign_review_state(db_session, v2, now=NOW)
    assert result.outcome is ReviewOutcome.CLOSING_DATE_ONLY
    assert v2.review_status is ReviewStatus.APPROVED


@pytest.mark.integration
@requires_db
async def test_material_change_of_approved_is_a_change_review(db_session: AsyncSession) -> None:
    common = await _setup(db_session)
    v1 = await _version(db_session, common, 1, BASE)
    await assign_review_state(db_session, v1, now=NOW)
    await _decide(db_session, v1, ReviewStatus.APPROVED)
    v2 = await _version(db_session, common, 2, changed("seniority"))
    result = await assign_review_state(db_session, v2, now=NOW)
    assert result.outcome is ReviewOutcome.CHANGE
    assert result.changed_fields == ("seniority",) and result.last_decided is v1
    assert (v2.review_status, v2.review_kind) == (ReviewStatus.PENDING_REVIEW, ReviewKind.CHANGE)


@pytest.mark.integration
@requires_db
async def test_rejected_stays_rejected_on_equal_content(db_session: AsyncSession) -> None:
    common = await _setup(db_session)
    v1 = await _version(db_session, common, 1, BASE)
    await assign_review_state(db_session, v1, now=NOW)
    await _decide(db_session, v1, ReviewStatus.REJECTED, RejectionReason.LOW_QUALITY)
    v2 = await _version(db_session, common, 2, copy.deepcopy(BASE))
    result = await assign_review_state(db_session, v2, now=NOW)
    assert result.outcome is ReviewOutcome.COPIED
    assert v2.review_status is ReviewStatus.REJECTED
    copied = await db_session.scalar(
        select(ExternalJobReviewHistory).where(
            ExternalJobReviewHistory.external_job_version_id == v2.id
        )
    )
    assert copied is not None
    assert (copied.actor_id, copied.reason_code) == (SYSTEM_ACTOR_ID, RejectionReason.LOW_QUALITY)


@pytest.mark.integration
@requires_db
async def test_change_of_rejected_carries_the_earlier_reason(db_session: AsyncSession) -> None:
    common = await _setup(db_session)
    v1 = await _version(db_session, common, 1, BASE)
    await assign_review_state(db_session, v1, now=NOW)
    await _decide(db_session, v1, ReviewStatus.REJECTED, RejectionReason.NOT_RELEVANT)
    v2 = await _version(db_session, common, 2, changed("description"))
    result = await assign_review_state(db_session, v2, now=NOW)
    assert result.outcome is ReviewOutcome.CHANGE_OF_REJECTED
    assert v2.review_kind is ReviewKind.CHANGE_OF_REJECTED
    from app.services.material_change import last_rejection

    assert result.last_decided is not None
    rejection = await last_rejection(db_session, result.last_decided.id)
    assert rejection is not None and rejection.reason_code is RejectionReason.NOT_RELEVANT


@pytest.mark.integration
@requires_db
async def test_newer_version_replaces_a_pending_one(db_session: AsyncSession) -> None:
    common = await _setup(db_session)
    v1 = await _version(db_session, common, 1, BASE)
    await assign_review_state(db_session, v1, now=NOW)
    await _decide(db_session, v1, ReviewStatus.APPROVED)
    v2 = await _version(db_session, common, 2, changed("title"))
    await assign_review_state(db_session, v2, now=NOW)
    v3 = await _version(db_session, common, 3, changed("location"))
    result = await assign_review_state(db_session, v3, now=NOW)
    # v3 is compared with the last *decided* version, not the pending v2.
    assert result.last_decided is v1 and result.changed_fields == ("location",)
    rows = (
        await db_session.scalars(
            select(ExternalJobVersion)
            .where(ExternalJobVersion.external_job_id == v1.external_job_id)
            .order_by(ExternalJobVersion.created_at)
        )
    ).all()
    assert [v.id for v in rows] == [v1.id, v2.id, v3.id]  # v2 kept in history
    current_pending = [v for v in rows[-1:] if v.review_status is ReviewStatus.PENDING_REVIEW]
    assert [v.id for v in current_pending] == [v3.id]  # one Review_Item: the newest
