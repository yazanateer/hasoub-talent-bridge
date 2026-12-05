"""Adapter registry lookup and source configuration rules (external-job-feed 3.1)."""

import uuid

import pytest

from app.adapters.base import (
    FetchResult,
    ProviderNotAvailable,
    SourceConfig,
    get_adapter,
)
from app.clients.safe_fetch import SafeFetcher
from app.models.enums import Provider
from app.services.external_source_rules import (
    literal_address_error,
    source_identifier_error,
    url_shape_error,
)


class _Adapter:
    async def fetch_open_jobs(
        self, source_config: SourceConfig, *, fetcher: SafeFetcher
    ) -> FetchResult:
        return FetchResult([], [])


def test_lookup_refuses_a_provider_without_an_adapter() -> None:
    adapters = {Provider.GREENHOUSE: _Adapter()}
    assert get_adapter(Provider.GREENHOUSE, "aws-dev", adapters) is adapters[Provider.GREENHOUSE]
    with pytest.raises(ProviderNotAvailable):
        get_adapter(Provider.LEVER, "dev", adapters)


def test_fixture_is_refused_outside_dev() -> None:
    adapters = {Provider.FIXTURE: _Adapter()}
    assert get_adapter(Provider.FIXTURE, "dev", adapters) is adapters[Provider.FIXTURE]
    with pytest.raises(ProviderNotAvailable):
        get_adapter(Provider.FIXTURE, "aws-dev", adapters)


@pytest.mark.parametrize("token", ["acme", "Acme-Labs", "acme.io", "a_1"])
def test_board_tokens_are_accepted(token: str) -> None:
    for provider in (Provider.GREENHOUSE, Provider.LEVER, Provider.ASHBY, Provider.WORKABLE):
        assert source_identifier_error(provider, token) is None


@pytest.mark.parametrize(
    "token", ["", "acme/../x", "evil.com/path", "http://x", "a b", "-lead", "x" * 101]
)
def test_board_tokens_that_could_be_a_host_or_path_are_refused(token: str) -> None:
    assert source_identifier_error(Provider.GREENHOUSE, token) is not None


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "file:///etc/passwd",
        "ftp://example.com/jobs",
        "https://user:pw@example.com/jobs",
        "https://example.com/a https://example.com/b",
        "https:///nohost",
        "https://127.0.0.1/jobs",
        "https://10.0.0.5/jobs",
        "https://169.254.169.254/latest",
        "https://[::1]/jobs",
        "https://localhost/jobs",
    ],
)
def test_structured_page_needs_one_public_http_url(url: str) -> None:
    assert source_identifier_error(Provider.STRUCTURED_PAGE, url) is not None


def test_structured_page_accepts_one_public_url() -> None:
    assert source_identifier_error(Provider.STRUCTURED_PAGE, "https://careers.example.com/") is None
    assert url_shape_error("https://careers.example.com/jobs?x=1") is None
    assert literal_address_error("https://93.184.216.34/") is None


def test_fixture_names() -> None:
    assert source_identifier_error(Provider.FIXTURE, "acme-sample") is None
    assert source_identifier_error(Provider.FIXTURE, "../etc") is not None


def test_source_config_carries_no_url_host_for_token_providers() -> None:
    config = SourceConfig(uuid.uuid4(), Provider.GREENHOUSE, "acme", "Acme")
    assert config.source_identifier == "acme"
