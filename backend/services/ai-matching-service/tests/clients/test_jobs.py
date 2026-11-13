"""Job sources: the HTTP client against a C4 stub, and the fixture client."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.clients.jobs import (
    FixtureJobClient,
    HttpJobClient,
    JobFixtureError,
    JobRead,
    JobServiceUnavailableError,
    build_job_client,
    load_job_fixture,
)
from app.core.config import Settings

BASE = "http://job.internal:8003"
FIXTURE = "app/fixtures/jobs.json"


def _job(job_id: str = "job-1", **overrides: Any) -> dict[str, Any]:
    job: dict[str, Any] = {
        "job_id": job_id,
        "version": 3,
        "title": "Backend Engineer",
        "company_name": "Acme (invented)",
        "location": "Haifa",
        "remote": "hybrid",
        "employment_type": "full_time",
        "seniority": "junior",
        "description": "Build services.",
        "required_skills": ["python", "docker"],
        "nice_to_have_skills": ["kafka"],
        "status": "Open",
        "updated_at": "2026-11-05T10:00:00Z",
    }
    job.update(overrides)
    return job


def _settings(**overrides: Any) -> Settings:
    return Settings(database_url="postgresql+asyncpg://unused/x", **overrides)


def _http(handler: object) -> HttpJobClient:
    return HttpJobClient(
        base_url=BASE,
        timeout_seconds=1,
        transport=httpx.MockTransport(handler),  # type: ignore[arg-type]
    )


# --- http ------------------------------------------------------------------------


async def test_http_list_asks_for_open_jobs_with_the_contract_parameters() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"items": [_job()], "next_cursor": "n1"})

    page = await _http(handle).list_open_jobs(
        updated_since=datetime(2026, 11, 1, tzinfo=UTC), cursor="c1"
    )

    assert seen[0].url.path == "/jobs"
    assert dict(seen[0].url.params) == {
        "status": "Open",
        "updated_since": "2026-11-01T00:00:00+00:00",
        "cursor": "c1",
    }
    assert page.next_cursor == "n1"
    assert page.items[0].version == 3 and page.items[0].required_skills == ["python", "docker"]


async def test_http_get_returns_the_job_or_none_on_404() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/jobs/job-1":
            return httpx.Response(200, json=_job())
        return httpx.Response(404)

    client = _http(handle)

    found = await client.get_job("job-1")
    assert found is not None and found.title == "Backend Engineer"
    assert await client.get_job("nope") is None


def _timeout(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("timed out", request=request)


def _refused(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("refused", request=request)


@pytest.mark.parametrize(
    "handler",
    [
        _timeout,
        _refused,
        lambda _: httpx.Response(503),
        lambda _: httpx.Response(200, text="not json"),
        lambda _: httpx.Response(200, json={"items": [{"job_id": "x"}]}),
    ],
)
async def test_http_faults_raise_unavailable_without_leaking_the_address(handler: object) -> None:
    client = _http(handler)

    for call in (client.list_open_jobs(updated_since=None, cursor=None), client.get_job("job-1")):
        with pytest.raises(JobServiceUnavailableError) as exc_info:
            await call
        assert "job.internal" not in str(exc_info.value) and "http" not in str(exc_info.value)


# --- fixture ---------------------------------------------------------------------


def test_fixture_file_validates_against_job_read_and_is_varied() -> None:
    jobs = load_job_fixture(FIXTURE)

    assert all(isinstance(job, JobRead) for job in jobs)
    open_jobs = [job for job in jobs if job.status == "Open"]
    assert len(open_jobs) >= 6
    assert len({job.job_id for job in jobs}) == len(jobs)
    assert {"junior", "mid"} <= {job.seniority for job in open_jobs}
    assert all(job.required_skills and job.nice_to_have_skills for job in open_jobs)
    # Canonical skill tokens are lower-case.
    assert all(
        skill == skill.lower()
        for job in jobs
        for skill in (*job.required_skills, *job.nice_to_have_skills)
    )

    def has(title: str, low: str, high: str) -> bool:
        return any(low <= char <= high for char in title)

    titles = [job.title for job in open_jobs]
    assert any(has(t, "؀", "ۿ") for t in titles), "an Arabic title"
    assert any(has(t, "֐", "׿") for t in titles), "a Hebrew title"
    assert any(t.isascii() for t in titles), "an English title"


def test_fixture_jobs_are_marked_invented() -> None:
    """8.8: no real employer appears in the local data."""
    assert all("(invented)" in job.company_name for job in load_job_fixture(FIXTURE))


async def test_fixture_client_lists_only_open_jobs_in_one_page() -> None:
    client = FixtureJobClient(FIXTURE)

    page = await client.list_open_jobs(updated_since=None, cursor=None)

    assert page.next_cursor is None
    assert len(page.items) >= 6 and all(job.status == "Open" for job in page.items)
    assert [job.updated_at for job in page.items] == sorted(job.updated_at for job in page.items)
    assert (await client.list_open_jobs(updated_since=None, cursor="anything")).items == []


async def test_fixture_client_filters_by_updated_since_and_gets_by_id() -> None:
    client = FixtureJobClient(FIXTURE)
    everything = (await client.list_open_jobs(updated_since=None, cursor=None)).items
    cutoff = everything[-2].updated_at

    recent = await client.list_open_jobs(updated_since=cutoff, cursor=None)

    assert [job.job_id for job in recent.items] == [job.job_id for job in everything[-2:]]
    first = everything[0]
    assert await client.get_job(first.job_id) == first
    assert await client.get_job("missing") is None
    # A closed job is still readable by id, just never listed as open.
    closed = next(job for job in load_job_fixture(FIXTURE) if job.status != "Open")
    assert await client.get_job(closed.job_id) == closed


def test_fixture_path_does_not_depend_on_the_working_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)

    assert len(load_job_fixture(FIXTURE)) >= 6


@pytest.mark.parametrize(
    "content", ["not json", json.dumps({"jobs": []}), json.dumps([{"job_id": "only-an-id"}])]
)
def test_invalid_fixture_is_rejected_naming_the_setting(tmp_path: Path, content: str) -> None:
    file = tmp_path / "jobs.json"
    file.write_text(content)

    with pytest.raises(JobFixtureError, match="JOB_FIXTURE_PATH"):
        FixtureJobClient(file)


def test_missing_fixture_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(JobFixtureError, match="JOB_FIXTURE_PATH"):
        FixtureJobClient(tmp_path / "absent.json")


# --- factory ---------------------------------------------------------------------


def test_factory_selects_the_source_by_kind() -> None:
    assert isinstance(build_job_client(_settings()), FixtureJobClient)
    assert isinstance(build_job_client(_settings(job_source_kind="http")), HttpJobClient)


def test_factory_rejects_an_unknown_kind_naming_the_supported_ones() -> None:
    settings = _settings()
    object.__setattr__(settings, "job_source_kind", "kafka")  # bypass Settings validation

    with pytest.raises(
        ValueError, match=r"Unknown JOB_SOURCE_KIND 'kafka'; supported: 'fixture', 'http'"
    ):
        build_job_client(settings)
