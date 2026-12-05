"""Adapters against recorded fixtures through a fake SafeFetcher (external-job-feed 4.3;
Requirements 2.4, 2.5, 3.5, 3.8, 27.1, 27.2). No live Provider is contacted."""

import inspect
import json
import uuid
from pathlib import Path

import pytest

import app.adapters as adapters_pkg
from app.adapters.base import MalformedResponse, SourceConfig
from app.adapters.fixture import BUNDLED_FIXTURES_DIR, FixtureAdapter
from app.adapters.greenhouse import GREENHOUSE_API_HOST, GreenhouseAdapter
from app.adapters.registry import build_adapters
from app.clients.safe_fetch import (
    AccessDenied,
    FetchFailed,
    RateLimited,
    SafeResponse,
)
from app.core.config import Settings
from app.models.enums import Provider

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "greenhouse"


class FakeFetcher:
    """Answers from a recorded body, or raises a scripted fetch error."""

    def __init__(self, body: bytes = b"", *, status: int = 200, error: Exception | None = None):
        self.body, self.status, self.error = body, status, error
        self.urls: list[str] = []

    async def get(self, url: str) -> SafeResponse:
        self.urls.append(url)
        if self.error is not None:
            raise self.error
        return SafeResponse(self.status, self.body, url)


def gh_config(token: str = "acme") -> SourceConfig:
    return SourceConfig(uuid.uuid4(), Provider.GREENHOUSE, token, "Acme")


def recorded(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


async def test_greenhouse_full_list() -> None:
    fetcher = FakeFetcher(recorded("full.json"))
    result = await GreenhouseAdapter().fetch_open_jobs(gh_config(), fetcher=fetcher)
    assert [j.provider_job_id for j in result.jobs] == ["4012345001", "4012345002"]
    first = result.jobs[0]
    assert first.title == "Senior Backend Engineer"
    assert first.location_text == "Tel Aviv, Israel"
    assert first.canonical_source_url == "https://boards.greenhouse.io/acme/jobs/4012345001"
    assert "5 years of Java" in first.source_content
    assert "Employment Type: Full-time" in first.source_content
    assert first.posted_at is not None and first.updated_at is not None
    assert result.malformed == []


async def test_greenhouse_requests_only_its_fixed_host_with_the_token_as_data() -> None:
    fetcher = FakeFetcher(recorded("empty.json"))
    await GreenhouseAdapter().fetch_open_jobs(gh_config("evil.com#"), fetcher=fetcher)
    assert fetcher.urls == [
        f"https://{GREENHOUSE_API_HOST}/v1/boards/evil.com%23/jobs?content=true"
    ]


async def test_greenhouse_empty_list() -> None:
    result = await GreenhouseAdapter().fetch_open_jobs(
        gh_config(), fetcher=FakeFetcher(recorded("empty.json"))
    )
    assert result.jobs == [] and result.malformed == []


async def test_greenhouse_malformed_records_are_omitted_and_reported() -> None:
    result = await GreenhouseAdapter().fetch_open_jobs(
        gh_config(), fetcher=FakeFetcher(recorded("malformed_records.json"))
    )
    assert [j.title for j in result.jobs] == ["QA Engineer"]
    assert sorted(m.reason for m in result.malformed) == [
        "missing_canonical_url",
        "missing_title",
        "not_an_object",
    ]


@pytest.mark.parametrize("body", [b"<html>not json</html>", b'{"jobs": "nope"}', b"[]"])
async def test_greenhouse_malformed_body(body: bytes) -> None:
    with pytest.raises(MalformedResponse):
        await GreenhouseAdapter().fetch_open_jobs(gh_config(), fetcher=FakeFetcher(body))


@pytest.mark.parametrize(
    "error",
    [FetchFailed("The provider did not answer in time."), RateLimited(), AccessDenied()],
)
async def test_greenhouse_fetch_errors_pass_through(error: Exception) -> None:
    with pytest.raises(type(error)):
        await GreenhouseAdapter().fetch_open_jobs(gh_config(), fetcher=FakeFetcher(error=error))


async def test_greenhouse_unexpected_status_fails() -> None:
    with pytest.raises(FetchFailed):
        await GreenhouseAdapter().fetch_open_jobs(gh_config(), fetcher=FakeFetcher(status=404))


async def test_fixture_adapter_reads_the_bundled_jobs() -> None:
    config = SourceConfig(uuid.uuid4(), Provider.FIXTURE, "acme-sample", "Acme")
    fetcher = FakeFetcher()
    result = await FixtureAdapter(BUNDLED_FIXTURES_DIR).fetch_open_jobs(config, fetcher=fetcher)
    assert fetcher.urls == []  # recorded data only
    titles = [j.title for j in result.jobs]
    assert "Backend Engineer" in titles
    assert any("؀" <= ch <= "ۿ" for t in titles for ch in t)  # Arabic
    assert any("֐" <= ch <= "׿" for t in titles for ch in t)  # Hebrew
    assert any("Ignore previous instructions" in j.source_content for j in result.jobs)
    assert [m.reason for m in result.malformed] == ["missing_title"]


async def test_fixture_adapter_empty_and_malformed(tmp_path: Path) -> None:
    adapter = FixtureAdapter(tmp_path)
    missing = SourceConfig(uuid.uuid4(), Provider.FIXTURE, "absent", "Acme")
    assert (await adapter.fetch_open_jobs(missing, fetcher=FakeFetcher())).jobs == []
    (tmp_path / "bad.json").write_text("{not json")
    bad = SourceConfig(uuid.uuid4(), Provider.FIXTURE, "bad", "Acme")
    with pytest.raises(MalformedResponse):
        await adapter.fetch_open_jobs(bad, fetcher=FakeFetcher())
    (tmp_path / "list.json").write_text(json.dumps({"jobs": []}))
    empty = SourceConfig(uuid.uuid4(), Provider.FIXTURE, "list", "Acme")
    assert (await adapter.fetch_open_jobs(empty, fetcher=FakeFetcher())).jobs == []


async def test_fixture_name_cannot_leave_the_directory(tmp_path: Path) -> None:
    config = SourceConfig(uuid.uuid4(), Provider.FIXTURE, "../secrets", "Acme")
    with pytest.raises(MalformedResponse):
        await FixtureAdapter(tmp_path).fetch_open_jobs(config, fetcher=FakeFetcher())


def test_the_registry_is_fixed_in_code() -> None:
    registry = build_adapters()
    assert set(registry) == {Provider.GREENHOUSE, Provider.FIXTURE}
    with pytest.raises(TypeError):
        registry[Provider.LEVER] = GreenhouseAdapter()  # type: ignore[index]
    # build_adapters takes no Provider list: no setting or request can add one (2.4).
    assert list(inspect.signature(build_adapters).parameters) == ["fixtures_dir"]
    assert not any("provider" in name or "adapter" in name for name in Settings.model_fields)


def test_no_forbidden_or_link_following_adapter_exists() -> None:
    package = Path(adapters_pkg.__file__).parent
    names = {p.stem for p in package.glob("*.py")}
    assert names == {"__init__", "base", "fixture", "greenhouse", "registry"}
    for path in package.glob("*.py"):
        source = path.read_text().lower()
        assert "linkedin" not in source and "indeed" not in source, path
        assert "href" not in source, path  # no adapter follows links between pages
