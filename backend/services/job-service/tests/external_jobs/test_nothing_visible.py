"""Nothing from the feed is visible before an HL_Admin approves it (external-job-feed
22.2; Requirements 8.7, 16.12, 18.1-18.5, 19.5, NFR 1.1).

Unapproved, rejected, missing and expired items exist; no Job exists for any of them,
so the candidate browsing scope, a Referrer's scope, the public board and the
Job_Read_Contract cannot show them, and no non-HL_Admin schema can carry source
content or linkage fields.
"""

import importlib
import pkgutil
import uuid
from datetime import timedelta

import pytest
from pydantic import BaseModel
from sqlalchemy import func, select

import app.schemas as schemas
from app.core.config import get_settings
from app.models.enums import JobSource, Presence
from app.models.external_job import ExternalJob
from app.models.job import Job
from app.services.job_queries import JobFilters, JobQueryService, PageRequest
from app.services.job_rules import JobScope
from tests.conftest import requires_db
from tests.external_jobs.api_harness import ApiHarness
from tests.external_jobs.builders import NOW, company_source_run, review_item
from tests.fakes import field, response_for

PROBE = "Zebra Feed Probe"
CONTENT_MARK = "zebra-source-content-marker"


async def _items(api: ApiHarness) -> list[uuid.UUID]:
    setup = await company_source_run(api.db, name="Zebra Corp")
    made = []
    for n, state in enumerate(("pending", "rejected", "missing", "expired")):
        normalized = response_for(PROBE)
        normalized["title"] = field(f"{PROBE} {state}")
        version = await review_item(
            api.db,
            setup=setup,
            provider_job_id=state,
            normalized=normalized,
            content=f"{PROBE} {state}\n{CONTENT_MARK}",
            now=NOW + timedelta(minutes=n),
        )
        if state == "rejected":
            response = await api.client.post(
                f"/admin/external-jobs/review-queue/{version.id}/reject",
                json={"reason_code": "other"},
            )
            assert response.status_code == 200
        if state in ("missing", "expired"):
            job = await api.db.get(ExternalJob, version.external_job_id)
            assert job is not None
            job.presence = Presence.MISSING if state == "missing" else Presence.EXPIRED
            version.presence = job.presence
            await api.db.commit()
        made.append(version.external_job_id)
    return made


@pytest.mark.integration
@requires_db
async def test_no_job_and_no_visibility_before_approval(api: ApiHarness) -> None:
    jobs_before = await api.db.scalar(select(func.count()).select_from(Job))
    external_ids = await _items(api)
    assert await api.db.scalar(select(func.count()).select_from(Job)) == jobs_before
    linked = await api.db.scalars(
        select(ExternalJob.linked_job_id).where(ExternalJob.id.in_(external_ids))
    )
    assert set(linked.all()) == {None}

    queries = JobQueryService(api.db)
    today = api.now.date()
    scopes = {
        "candidate": JobScope(open_only=True, today=today),
        "referrer": JobScope(posted_by=uuid.uuid4(), source=JobSource.REFERRAL, today=today),
        "contract": JobScope(today=today),
    }
    for name, scope in scopes.items():
        page = await queries.list_jobs(
            scope=scope, filters=JobFilters(q=PROBE), page=PageRequest(limit=100)
        )
        assert page.items == [], name

    api.as_(None)  # anonymous: the public board
    public = await api.client.get("/public/jobs", params={"q": PROBE})
    assert (
        public.status_code == 200 and PROBE not in public.text and CONTENT_MARK not in public.text
    )
    contract = await api.client.get(
        "/internal/v1/jobs",
        params={"q": PROBE},
        headers={"X-Internal-Api-Key": get_settings().job_internal_api_key},
    )
    assert contract.status_code == 200, contract.text
    assert PROBE not in contract.text and CONTENT_MARK not in contract.text


@pytest.mark.integration
@requires_db
async def test_unapproved_items_stay_out_of_the_queue_count_when_hidden(api: ApiHarness) -> None:
    await _items(api)
    queue = (
        await api.client.get("/admin/external-jobs/review-queue", params={"limit": 100})
    ).json()
    titles = [i["title"] for i in queue["items"]]
    assert f"{PROBE} pending" in titles and f"{PROBE} missing" in titles
    assert f"{PROBE} rejected" not in titles and f"{PROBE} expired" not in titles


def _non_admin_models() -> list[type[BaseModel]]:
    found = []
    for info in pkgutil.iter_modules(schemas.__path__):
        if info.name in ("external_jobs", "job_admin"):
            continue
        module = importlib.import_module(f"app.schemas.{info.name}")
        for value in vars(module).values():
            if (
                isinstance(value, type)
                and issubclass(value, BaseModel)
                and value.__module__ == module.__name__
            ):
                found.append(value)
    return found


@pytest.mark.parametrize("model", _non_admin_models(), ids=lambda m: f"{m.__module__}.{m.__name__}")
def test_no_non_admin_schema_can_carry_source_content(model: type[BaseModel]) -> None:
    for name in model.model_fields:
        for word in (
            "source_content",
            "normalized_job",
            "review_status",
            "ingestion_run",
            "provenance",
        ):
            assert word not in name, (model, name)


def test_the_ai_request_carries_one_version_only() -> None:
    from app.clients.ai_matching import NormalizeJobRequest

    assert set(NormalizeJobRequest.model_fields) == {
        "external_job_version_id",
        "title",
        "location_text",
        "source_content",
        "language_hint",
    }
    assert NormalizeJobRequest.model_fields["source_content"].annotation is str
