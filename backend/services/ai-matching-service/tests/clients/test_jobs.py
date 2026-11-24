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
        internal_key=KEY,
        transport=httpx.MockTransport(handler),  # type: ignore[arg-type]
    )


# --- http: job-service's Job_Read_Contract v1 -------------------------------------

KEY = "local-dev-job-internal-key"
JOB_ID = "0b0f7d2e-1c11-4a51-9a10-000000000001"


def _contract(job_id: str = JOB_ID, **overrides: Any) -> dict[str, Any]:
    """A job as job-service's ``JobContractRead`` serialises it, with the fields matching
    does not use (salary, application link, who posted it...) present on purpose."""
    job: dict[str, Any] = {
        "id": job_id,
        "title": "Backend Engineer",
        "company_name": "Acme (invented)",
        "location": "Haifa",
        "is_remote": False,
        "employment_type": "Full_Time",
        "seniority": "Junior",
        "description": "Build services.",
        "required_skills": ["python", "docker"],
        "nice_to_have_skills": ["kafka"],
        "salary": {"min": 1, "max": 2, "currency": "ILS"},
        "application_link": "https://example.com/apply",
        "source": "Referral",
        "posted_by": "11111111-1111-4111-8111-111111111111",
        "status": "Open",
        "expiry_date": "2026-12-31",
        "is_open": True,
        "revision": 3,
        "created_at": "2026-11-01T09:00:00Z",
        "updated_at": "2026-11-05T10:00:00Z",
        "closed_reason": None,
        "closed_at": None,
    }
    job.update(overrides)
    return job


async def test_http_list_asks_for_open_jobs_with_the_contract_parameters_and_key() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"items": [_contract()], "next_cursor": "n1"})

    page = await _http(handle).list_open_jobs(
        updated_since=datetime(2026, 11, 1, tzinfo=UTC), cursor="c1"
    )

    assert seen[0].url.path == "/internal/v1/jobs"
    # No `updated_since`: the contract does not have one. The key travels as a header.
    assert dict(seen[0].url.params) == {
        "status": "Open",
        "is_open": "true",
        "limit": "100",
        "cursor": "c1",
    }
    assert seen[0].headers["X-Internal-Api-Key"] == KEY
    assert page.next_cursor == "n1"
    [job] = page.items
    assert (job.job_id, job.version, job.status) == (JOB_ID, 3, "Open")
    assert job.required_skills == ["python", "docker"] and job.nice_to_have_skills == ["kafka"]
    assert job.updated_at == datetime(2026, 11, 5, 10, tzinfo=UTC)


def test_the_contract_job_is_mapped_to_the_services_own_shape() -> None:
    from app.clients.jobs import JobContractRead, to_job_read

    mapped = to_job_read(JobContractRead.model_validate(_contract(is_remote=True)))

    assert mapped.model_dump() == {
        "job_id": JOB_ID,
        "version": 3,
        "title": "Backend Engineer",
        "company_name": "Acme (invented)",
        "location": "Haifa",
        "remote": "remote",
        "employment_type": "Full_Time",
        "seniority": "Junior",
        "description": "Build services.",
        "required_skills": ["python", "docker"],
        "nice_to_have_skills": ["kafka"],
        "status": "Open",
        "updated_at": datetime(2026, 11, 5, 10, tzinfo=UTC),
    }
    # A job that is not remote may be on-site or hybrid: the contract does not say.
    assert to_job_read(JobContractRead.model_validate(_contract())).remote is None


@pytest.mark.parametrize(
    ("status", "is_open", "expected"),
    [
        ("Open", True, "Open"),
        # Past its expiry date, waiting for the sweep: accepts nobody, so not open here.
        ("Open", False, "Closed"),
        ("Paused", False, "Paused"),
        ("Closed", False, "Closed"),
    ],
)
async def test_only_a_job_that_accepts_candidates_now_is_open(
    status: str, is_open: bool, expected: str
) -> None:
    client = _http(lambda _: httpx.Response(200, json=_contract(status=status, is_open=is_open)))

    job = await client.get_job(JOB_ID)

    assert job is not None and job.status == expected


async def test_http_get_returns_the_job_or_none_for_an_unknown_or_malformed_id() -> None:
    seen: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        if request.url.path == f"/internal/v1/jobs/{JOB_ID}":
            return httpx.Response(200, json=_contract())
        if request.url.path.endswith("not-a-uuid"):
            return httpx.Response(422, json={"detail": "not a uuid"})
        return httpx.Response(404)

    client = _http(handle)

    found = await client.get_job(JOB_ID)
    assert found is not None and found.title == "Backend Engineer"
    assert await client.get_job("00000000-0000-4000-8000-000000000000") is None
    assert await client.get_job("not-a-uuid") is None


async def test_a_wrong_key_is_unavailable_not_an_empty_list() -> None:
    """Both services disagreeing on the key must never look like "no open jobs"."""
    client = _http(lambda _: httpx.Response(401))

    for call in (client.list_open_jobs(updated_since=None, cursor=None), client.get_job(JOB_ID)):
        with pytest.raises(JobServiceUnavailableError, match="rejected the internal api key"):
            await call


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
        lambda _: httpx.Response(200, json={"items": [{"id": "x"}]}),
        # The old, invented shape is not the contract: it must not be accepted silently.
        lambda _: httpx.Response(200, json={"items": [{"job_id": "x", "version": 1}]}),
    ],
)
async def test_http_faults_raise_unavailable_without_leaking_the_address(handler: object) -> None:
    client = _http(handler)

    for call in (client.list_open_jobs(updated_since=None, cursor=None), client.get_job(JOB_ID)):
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


def test_the_factory_hands_the_configured_key_to_the_http_client() -> None:
    settings = _settings(job_source_kind="http", job_service_internal_api_key="another-key")

    client = build_job_client(settings)

    assert isinstance(client, HttpJobClient)
    assert client._http.headers["X-Internal-Api-Key"] == "another-key"


def test_factory_rejects_an_unknown_kind_naming_the_supported_ones() -> None:
    settings = _settings()
    object.__setattr__(settings, "job_source_kind", "kafka")  # bypass Settings validation

    with pytest.raises(
        ValueError, match=r"Unknown JOB_SOURCE_KIND 'kafka'; supported: 'fixture', 'http'"
    ):
        build_job_client(settings)
