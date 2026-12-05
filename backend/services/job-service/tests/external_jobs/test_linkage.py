"""The external linkage on the HL_Admin job detail only (external-job-feed 16.1;
Requirements 16.11, 16.12, 19.5)."""

import importlib
import pkgutil

import pytest
from pydantic import BaseModel

import app.schemas as schemas
from tests.conftest import requires_db
from tests.external_jobs.api_harness import ApiHarness
from tests.external_jobs.builders import review_item

LINKAGE_WORDS = ("external_linkage", "canonical_source_url", "review_item", "provenance")


@pytest.mark.integration
@requires_db
async def test_admin_job_detail_shows_where_a_linked_job_came_from(api: ApiHarness) -> None:
    version = await review_item(api.db)
    version_id, url = version.id, version.canonical_source_url
    approved = await api.client.post(
        f"/admin/external-jobs/review-queue/{version_id}/approve", json={}
    )
    assert approved.status_code == 200
    job_id = approved.json()["linked_job_id"]
    detail = (await api.client.get(f"/admin/jobs/{job_id}")).json()
    linkage = detail["external_linkage"]
    assert linkage["canonical_source_url"] == url
    assert linkage["review_item_id"] == str(version_id)
    assert (linkage["provider"], linkage["external_company"]) == ("fixture", "Acme")


@pytest.mark.integration
@requires_db
async def test_an_ordinary_job_has_no_linkage(api: ApiHarness) -> None:
    created = await api.client.post(
        "/admin/jobs",
        json={
            "title": "QA",
            "company_name": "Acme",
            "location": "Haifa",
            "employment_type": "Full_Time",
            "seniority": "Mid",
            "description": "Test things.",
            "application_link": "https://acme.example.com/qa",
            "expiry_date": "2027-03-01",
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["external_linkage"] is None


def _models() -> list[type[BaseModel]]:
    found = []
    for info in pkgutil.iter_modules(schemas.__path__):
        if info.name in ("external_jobs", "job_admin"):
            continue  # HL_Admin-only modules
        module = importlib.import_module(f"app.schemas.{info.name}")
        for value in vars(module).values():
            if (
                isinstance(value, type)
                and issubclass(value, BaseModel)
                and value.__module__ == module.__name__
            ):
                found.append(value)
    return found


@pytest.mark.parametrize("model", _models(), ids=lambda m: f"{m.__module__}.{m.__name__}")
def test_no_other_response_schema_carries_linkage_fields(model: type[BaseModel]) -> None:
    for name in model.model_fields:
        assert not any(word in name for word in LINKAGE_WORDS), (model, name)
