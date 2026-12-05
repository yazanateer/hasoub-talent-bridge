"""The Review_Queue over HTTP (external-job-feed 14.5; Requirements 13.3, 13.5, 13.6, 14.4,
15.1, 16.1, 16.5, 16.8, 16.9, 17.1, 17.2, 17.5, 27.4, 27.6)."""

import uuid
from datetime import date, timedelta
from typing import Any

import pytest
from sqlalchemy import func, select

from app.models.duplicate_flag import DuplicateFlag
from app.models.enums import (
    DuplicateOtherKind,
    DuplicateStrength,
    JobSource,
    JobStatus,
    Presence,
    ReviewStatus,
    SkillKind,
)
from app.models.external_job import ExternalJob
from app.models.external_job_history import ExternalJobReviewHistory
from app.models.job import Job
from app.services.identity_dedupe import upsert_external_job
from app.services.material_change import assign_review_state
from tests.conftest import requires_db
from tests.external_jobs.api_harness import ADMIN, ApiHarness
from tests.external_jobs.builders import NOW, company_source_run, esj, review_item
from tests.fakes import field, response_for

pytestmark = [pytest.mark.integration, requires_db]

BASE = "/admin/external-jobs/review-queue"


async def jobs_from(api: ApiHarness, version_id: uuid.UUID) -> list[Job]:
    from app.models.external_job_version import ExternalJobVersion

    linked = await api.db.scalar(
        select(ExternalJob.linked_job_id)
        .join(ExternalJobVersion, ExternalJobVersion.external_job_id == ExternalJob.id)
        .where(ExternalJobVersion.id == version_id)
        .execution_options(populate_existing=True)
    )
    if linked is None:
        return []
    job = await api.db.get(Job, linked)
    return [job] if job else []


async def test_approval_creates_exactly_one_hl_posted_job(api: ApiHarness) -> None:
    version = await review_item(api.db)
    version_id = version.id
    assert await jobs_from(api, version_id) == []  # nothing before approval
    response = await api.client.post(f"{BASE}/{version_id}/approve", json={})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["review_status"] == "Approved"
    [job] = await jobs_from(api, version_id)
    job_id = job.id
    expected = response_for("Backend Engineer")
    assert (job.source, job.status, job.posted_by) == (
        JobSource.HL_POSTED,
        JobStatus.OPEN,
        ADMIN.account_id,
    )
    assert job.company_name == "Acme"
    assert job.title == expected["title"]["value"]
    assert job.application_link == "https://jobs.example.com/acme/1/apply"
    assert job.expiry_date == date(2027, 1, 31)  # the stated closing date
    assert job.employment_type.value == expected["employment_type"]["value"]
    assert [s.name for s in job.skills if s.kind is SkillKind.REQUIRED] == [
        r["value"] for r in expected["requirements"]
    ]
    assert body["history"][-1]["to_status"] == "Approved"
    assert body["history"][-1]["actor_id"] == str(ADMIN.account_id)
    again = await api.client.post(f"{BASE}/{version_id}/approve", json={})
    assert again.status_code == 409
    assert again.json()["error"]["current_status"] == "Approved"  # the loser learns the status
    count = await api.db.scalar(select(func.count()).select_from(Job).where(Job.id == job_id))
    assert count == 1


async def test_open_ended_job_expires_after_the_default_window(api: ApiHarness) -> None:
    version = await review_item(
        api.db,
        normalized=response_for("Backend Engineer", closing_date=field(None)),
        apply_url=None,
    )
    version_id = version.id
    assert (await api.client.post(f"{BASE}/{version_id}/approve", json={})).status_code == 200
    [job] = await jobs_from(api, version_id)
    assert job.expiry_date == api.now.date() + timedelta(days=30)
    assert job.application_link == version.canonical_source_url


async def test_missing_values_block_approval_until_supplied(api: ApiHarness) -> None:
    normalized = response_for("Engineer")  # the minimal example: nothing stated
    version = await review_item(api.db, normalized=normalized)
    version_id = version.id
    detail = (await api.client.get(f"{BASE}/{version_id}")).json()
    assert detail["needs_value"] == ["employment_type", "seniority", "location"]
    response = await api.client.post(f"{BASE}/{version_id}/approve", json={"seniority": "Mid"})
    assert response.status_code == 422
    assert set(response.json()["error"]["fields"]) == {"employment_type", "location"}
    assert await jobs_from(api, version_id) == []
    supplied = {
        "employment_type": "Full_Time",
        "seniority": "Mid",
        "is_remote": True,
        "description": "Build things.",
    }
    response = await api.client.post(f"{BASE}/{version_id}/approve", json=supplied)
    assert response.status_code == 200, response.text
    assert response.json()["history"][-1]["changed_fields"] == sorted(supplied)


async def test_job_rule_failure_creates_nothing(api: ApiHarness) -> None:
    version = await review_item(api.db)
    version_id = version.id
    response = await api.client.post(
        f"{BASE}/{version_id}/approve", json={"expiry_date": "2020-01-01"}
    )
    assert response.status_code == 422 and response.json()["error"]["fields"] == ["expiry_date"]
    assert await jobs_from(api, version_id) == []
    detail = (await api.client.get(f"{BASE}/{version_id}")).json()
    assert detail["review_status"] == "Pending_Review" and detail["history"] == []


async def test_duplicate_flag_needs_a_confirmation(api: ApiHarness) -> None:
    version = await review_item(api.db)
    version_id = version.id
    api.db.add(
        DuplicateFlag(
            id=uuid.uuid4(),
            external_job_version_id=version_id,
            strength=DuplicateStrength.STRONG,
            other_kind=DuplicateOtherKind.EXTERNAL_JOB,
            other_id=version.external_job_id,
            signals=["canonical_url"],
            created_at=NOW,
        )
    )
    await api.db.commit()
    response = await api.client.post(f"{BASE}/{version_id}/approve", json={})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "duplicate_flag_confirmation_required"
    response = await api.client.post(
        f"{BASE}/{version_id}/approve", json={"confirm_duplicates": True}
    )
    assert response.status_code == 200
    [flag] = response.json()["duplicate_flags"]
    assert flag["confirmed"] is True and flag["signals"] == ["canonical_url"]


async def test_an_expired_item_cannot_be_approved(api: ApiHarness) -> None:
    version = await review_item(api.db)
    version_id = version.id
    version.presence = Presence.EXPIRED
    await api.db.commit()
    response = await api.client.post(f"{BASE}/{version_id}/approve", json={})
    assert response.status_code == 409 and response.json()["error"]["code"] == "review_item_expired"
    queue = (await api.client.get(BASE)).json()["items"]
    assert version_id not in {uuid.UUID(i["id"]) for i in queue}


async def test_rejection_needs_a_reason_and_creates_no_job(api: ApiHarness) -> None:
    version = await review_item(api.db)
    version_id = version.id
    assert (await api.client.post(f"{BASE}/{version_id}/reject", json={})).status_code == 422
    response = await api.client.post(
        f"{BASE}/{version_id}/reject", json={"reason_code": "not_relevant", "note": "Not tech"}
    )
    assert response.status_code == 200
    last = response.json()["history"][-1]
    assert (last["to_status"], last["reason_code"], last["note"]) == (
        "Rejected",
        "not_relevant",
        "Not tech",
    )
    assert await jobs_from(api, version_id) == []


async def test_rejected_content_stays_rejected(api: ApiHarness) -> None:
    setup = await company_source_run(api.db)
    v1 = await review_item(api.db, setup=setup, content="v1")
    v1_id = v1.id
    await api.client.post(f"{BASE}/{v1_id}/reject", json={"reason_code": "low_quality"})
    v2 = await review_item(api.db, setup=setup, content="v1 again", now=NOW + timedelta(hours=1))
    assert v2.review_status is ReviewStatus.REJECTED
    queue = (await api.client.get(BASE, params={"source_id": str(setup[1].id)})).json()["items"]
    assert queue == []


async def test_change_review_updates_the_linked_job_only_when_approved(api: ApiHarness) -> None:
    setup = await company_source_run(api.db)
    v1 = await review_item(api.db, setup=setup, content="v1")
    v1_id = v1.id
    await api.client.post(f"{BASE}/{v1_id}/approve", json={})
    [job] = await jobs_from(api, v1_id)
    original_title = job.title
    changed = response_for("Backend Engineer")
    changed["title"] = field("Senior Backend Engineer")
    v2 = await review_item(
        api.db, setup=setup, content="v2", normalized=changed, now=NOW + timedelta(hours=1)
    )
    v2_id = v2.id
    v2_id = v2.id
    detail = (await api.client.get(f"{BASE}/{v2_id}")).json()
    assert detail["review_kind"] == "change"
    assert [d["field"] for d in detail["differences_from_last_decision"]] == ["title"]
    assert [d["field"] for d in detail["differences_from_linked_job"]] == ["title"]
    await api.db.refresh(job)
    assert job.title == original_title  # unchanged while pending (13.3)
    response = await api.client.post(f"{BASE}/{v2_id}/approve", json={})
    assert response.status_code == 200, response.text
    await api.db.refresh(job)
    assert job.title == "Senior Backend Engineer"
    assert len(await jobs_from(api, v2_id)) == 1


async def test_rejecting_a_change_leaves_the_linked_job_open(api: ApiHarness) -> None:
    setup = await company_source_run(api.db)
    v1 = await review_item(api.db, setup=setup, content="v1")
    v1_id = v1.id
    await api.client.post(f"{BASE}/{v1_id}/approve", json={})
    [job] = await jobs_from(api, v1_id)
    v2 = await review_item(
        api.db,
        setup=setup,
        content="v2",
        normalized=response_for("Backend Engineer", description=field("New text")),
        now=NOW + timedelta(hours=1),
    )
    v2_id = v2.id
    response = await api.client.post(f"{BASE}/{v2_id}/reject", json={"reason_code": "other"})
    assert response.status_code == 200
    await api.db.refresh(job)
    assert job.status is JobStatus.OPEN and job.description != "New text"


async def test_change_of_rejected_shows_the_earlier_reason(api: ApiHarness) -> None:
    setup = await company_source_run(api.db)
    v1 = await review_item(api.db, setup=setup, content="v1")
    v1_id = v1.id
    await api.client.post(
        f"{BASE}/{v1_id}/reject", json={"reason_code": "duplicate", "note": "dup"}
    )
    v2 = await review_item(
        api.db,
        setup=setup,
        content="v2",
        normalized=response_for("Backend Engineer", seniority=field("Senior")),
        now=NOW + timedelta(hours=1),
    )
    v2_id = v2.id
    detail = (await api.client.get(f"{BASE}/{v2_id}")).json()
    assert detail["review_kind"] == "change_of_rejected"
    assert detail["previous_rejection"]["reason_code"] == "duplicate"


async def test_queue_order_filters_and_pages(api: ApiHarness) -> None:
    setup = await company_source_run(api.db)
    made = [
        await review_item(
            api.db, setup=setup, provider_job_id=str(i), now=NOW + timedelta(minutes=i)
        )
        for i in range(5)
    ]
    warned = response_for("Data Analyst")
    made.append(
        await review_item(
            api.db,
            setup=setup,
            provider_job_id="w",
            normalized=warned,
            now=NOW + timedelta(minutes=9),
        )
    )
    params: dict[str, Any] = {"source_id": str(setup[1].id), "limit": 2}
    seen: list[str] = []
    cursor = None
    while True:
        page = (
            await api.client.get(BASE, params={**params, **({"cursor": cursor} if cursor else {})})
        ).json()
        seen += [i["id"] for i in page["items"]]
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert seen == [str(v.id) for v in made]  # oldest first, every item once
    warnings = (
        await api.client.get(BASE, params={"source_id": str(setup[1].id), "has_warnings": True})
    ).json()
    assert [i["id"] for i in warnings["items"]] == [str(made[-1].id)]
    item = (await api.client.get(BASE, params={"source_id": str(setup[1].id), "limit": 1})).json()[
        "items"
    ][0]
    assert {
        "title",
        "company",
        "provider",
        "location",
        "kind",
        "first_seen_at",
        "duplicate_strength",
        "has_warnings",
    } <= set(item)
    assert (await api.client.get(BASE, params={"cursor": "not-a-cursor"})).status_code == 422
    assert (await api.client.get(f"{BASE}/count")).json()["count"] >= 6


async def test_needs_processing_and_retry(api: ApiHarness) -> None:
    company, source, run = await company_source_run(api.db)
    result = await upsert_external_job(
        api.db,
        source_id=source.id,
        company_id=company.id,
        company_display_name="Acme",
        job=esj("np"),
        run_id=run.id,
        now=NOW,
        max_content_bytes=200_000,
    )
    assert result.version is not None
    listed = (await api.client.get(f"{BASE}/needs-processing")).json()
    assert str(result.version.id) in {i["id"] for i in listed}
    queue = (await api.client.get(BASE, params={"source_id": str(source.id)})).json()["items"]
    assert queue == []
    calls: list[uuid.UUID] = []

    async def normalizer(version_id: uuid.UUID) -> bool:
        calls.append(version_id)
        return False

    from app.api.deps import get_review_queue_service
    from app.services.review_queue import ReviewQueueService

    api.app.dependency_overrides[get_review_queue_service] = lambda: ReviewQueueService(
        api.db,
        open_ended_expiry_days=30,
        max_normalization_attempts=3,
        normalizer=normalizer,
        clock=lambda: api.now,
    )
    result.version.normalization_attempts = 3
    await api.db.commit()
    response = await api.client.post(f"{BASE}/{result.version.id}/retry")
    assert response.status_code == 200 and calls == [result.version.id]
    assert response.json()["normalization_status"] == "Pending"


async def test_history_is_appended_for_every_decision(api: ApiHarness) -> None:
    version = await review_item(api.db)
    version_id = version.id
    await api.client.post(f"{BASE}/{version_id}/reject", json={"reason_code": "other"})
    rows = (
        await api.db.scalars(
            select(ExternalJobReviewHistory).where(
                ExternalJobReviewHistory.external_job_version_id == version_id
            )
        )
    ).all()
    assert [(r.from_status, r.to_status) for r in rows] == [
        (ReviewStatus.PENDING_REVIEW, ReviewStatus.REJECTED)
    ]


async def test_assign_after_approval_copies_on_equal_content(api: ApiHarness) -> None:
    setup = await company_source_run(api.db)
    v1 = await review_item(api.db, setup=setup, content="v1")
    v1_id = v1.id
    await api.client.post(f"{BASE}/{v1_id}/approve", json={})
    v2 = await review_item(api.db, setup=setup, content="v1 reworded", now=NOW + timedelta(hours=1))
    assert v2.review_status is ReviewStatus.APPROVED
    assert (await assign_review_state(api.db, v2, now=NOW)).is_review_item is False
