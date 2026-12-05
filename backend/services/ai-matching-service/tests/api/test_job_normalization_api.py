"""POST /internal/v1/jobs/normalize (external-job-feed 5.6; Requirements 10.2, 20.6, 22.5).

No job-service runs and no database is used."""

import uuid
from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.internal_job_normalization import get_model_client
from app.core.config import get_settings
from app.main import create_app
from app.schemas.job_normalization import NormalizedJobOut
from app.services.job_drafts import JobFieldDraft
from app.services.model_client import StubModelClient

KEY = "local-dev-job-normalization-key"


class CountingModel(StubModelClient):
    def __init__(self) -> None:
        self.calls = 0

    async def extract_job(
        self, *, title: str, location_text: str, source_content: str
    ) -> list[JobFieldDraft]:
        self.calls += 1
        drafts = await super().extract_job(
            title=title, location_text=location_text, source_content=source_content
        )
        # A model that proposes something untraceable: it must never come back.
        return [*drafts, JobFieldDraft("requirement", "10 years of Rust", 0, 3, 0.99)]


@pytest.fixture
async def harness(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[tuple[AsyncClient, CountingModel]]:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy")
    get_settings.cache_clear()
    app = create_app()
    model = CountingModel()
    app.dependency_overrides[get_model_client] = lambda: model
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client, model
    get_settings.cache_clear()


def body(
    content: str = "Backend Engineer\nFull-time.\n\nRequirements\n- Python",
) -> dict[str, object]:
    return {
        "external_job_version_id": str(uuid.uuid4()),
        "title": "Backend Engineer",
        "location_text": "Haifa",
        "source_content": content,
    }


@pytest.mark.parametrize(
    "headers",
    [{}, {"X-Internal-Api-Key": "wrong"}, {"X-Internal-Key": "dev-internal-key"}],
)
async def test_without_a_valid_key_401_and_no_model_call(
    harness: tuple[AsyncClient, CountingModel], headers: dict[str, str]
) -> None:
    client, model = harness
    response = await client.post("/internal/v1/jobs/normalize", json=body(), headers=headers)
    assert response.status_code == 401
    assert model.calls == 0


async def test_schema_shaped_response(harness: tuple[AsyncClient, CountingModel]) -> None:
    client, model = harness
    response = await client.post(
        "/internal/v1/jobs/normalize", json=body(), headers={"X-Internal-Api-Key": KEY}
    )
    assert response.status_code == 200
    out = NormalizedJobOut.model_validate(response.json())
    assert out.title.value == "Backend Engineer"
    assert out.employment_type.value == "Full_Time"
    assert [r.value for r in out.requirements] == ["Python"]
    assert model.calls == 1


async def test_unknown_request_fields_and_oversized_content_are_rejected(
    harness: tuple[AsyncClient, CountingModel],
) -> None:
    client, model = harness
    headers = {"X-Internal-Api-Key": KEY}
    extra = {**body(), "candidate_id": "x"}
    assert (
        await client.post("/internal/v1/jobs/normalize", json=extra, headers=headers)
    ).status_code == 422
    big = body("x" * 200_001)
    assert (
        await client.post("/internal/v1/jobs/normalize", json=big, headers=headers)
    ).status_code == 422
    assert model.calls == 0


async def test_the_route_is_internal_and_versioned(
    harness: tuple[AsyncClient, CountingModel],
) -> None:
    client, _ = harness
    paths = (await client.get("/openapi.json")).json()["paths"]
    assert "/internal/v1/jobs/normalize" in paths
    assert not any(p.startswith("/jobs/normalize") or p.startswith("/normalize") for p in paths)
