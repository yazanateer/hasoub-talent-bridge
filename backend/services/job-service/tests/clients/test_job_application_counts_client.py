"""HttpJobApplicationCountSource against httpx.MockTransport, with application-service's
Job_Application_Count_Contract v1 golden JSON (admin-dashboard-and-analytics 2.3, 5.2, 7.6)."""

import json
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.clients.job_application_counts import (
    HttpJobApplicationCountSource,
    JobApplicationCounts,
    JobApplicationCountUnavailableError,
    UnavailableJobApplicationCountSource,
    build_job_application_count_source,
)
from app.core.config import Settings

GOLDEN: dict[str, Any] = json.loads(
    (
        Path(__file__).parents[1] / "contract" / "vendored" / "job_application_counts.v1.json"
    ).read_text("utf-8")
)
JOB_IDS = [uuid.UUID(i) for i in GOLDEN["request"]["job_ids"]]
DB = "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy"


def _source(handler: Any) -> HttpJobApplicationCountSource:
    return HttpJobApplicationCountSource(
        base_url="http://application.internal:8004",
        timeout_seconds=3,
        internal_api_key="app-key",
        transport=httpx.MockTransport(handler),
    )


async def test_golden_body_and_request() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=GOLDEN["response"])

    counts = await _source(handler).get_counts(JOB_IDS)

    assert counts == {
        JOB_IDS[0]: JobApplicationCounts(interested=2, submitted=1),
        JOB_IDS[1]: JobApplicationCounts(interested=0, submitted=0),
    }
    assert seen[0].url.path == "/internal/v1/job-application-counts"
    assert seen[0].headers["X-Internal-Api-Key"] == "app-key"
    assert json.loads(seen[0].content) == GOLDEN["request"]


async def test_batches_of_100() -> None:
    sizes: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        ids = json.loads(request.content)["job_ids"]
        sizes.append(len(ids))
        return httpx.Response(
            200, json={"counts": {i: {"interested": 1, "submitted": 0} for i in ids}}
        )

    ids = [uuid.uuid4() for _ in range(205)]
    counts = await _source(handler).get_counts([*ids, ids[0]])
    assert sizes == [100, 100, 5] and len(counts) == 205


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(401, json={}),
        httpx.Response(500, text="boom"),
        httpx.Response(200, text="nope"),
        httpx.Response(200, json={"counts": {}}),  # an id left out
        httpx.Response(200, json={"counts": {"x": {"interested": 1, "submitted": 0}}}),
        httpx.Response(
            200,
            json={
                "counts": {
                    "00000000-0000-4000-8000-000000000021": {"interested": -1, "submitted": 0}
                }
            },
        ),
        httpx.Response(
            200,
            json={
                "counts": {
                    "00000000-0000-4000-8000-000000000021": {"interested": "2", "submitted": 0}
                }
            },
        ),
    ],
)
async def test_bad_answers_are_unavailable(response: httpx.Response) -> None:
    with pytest.raises(JobApplicationCountUnavailableError) as caught:
        await _source(lambda _: response).get_counts(JOB_IDS[:1])
    assert "application.internal" not in str(caught.value)


async def test_a_timeout_is_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("slow", request=request)

    with pytest.raises(JobApplicationCountUnavailableError, match="request failed"):
        await _source(handler).get_counts(JOB_IDS)


async def test_unavailable_kind_and_selection() -> None:
    with pytest.raises(JobApplicationCountUnavailableError):
        await UnavailableJobApplicationCountSource().get_counts(JOB_IDS)
    assert isinstance(
        build_job_application_count_source(Settings(database_url=DB)),
        UnavailableJobApplicationCountSource,
    )
    assert isinstance(
        build_job_application_count_source(
            Settings(database_url=DB, job_application_count_source_kind="http")
        ),
        HttpJobApplicationCountSource,
    )
