"""The Adapter interface and the Provider_Allowlist registry (external-job-feed 2.4, 3.1-3.4).

``app/adapters/registry.py`` maps a Provider to its Adapter in one literal dict,
in code and only in code: no setting, request or database row can add a Provider
(2.4). A Provider in the enum without an entry there cannot be read. ``fixture``
is registered for local development and refused outside ``APP_ENV=dev`` (2.7).
"""

import uuid
from collections.abc import Mapping
from datetime import date
from typing import NamedTuple, Protocol

from app.clients.safe_fetch import SafeFetcher
from app.models.enums import Provider

DEV_APP_ENV = "dev"


class ExternalSourceJob(NamedTuple):
    """One open job as an Adapter returns it, Provider-independent (3.4)."""

    provider_job_id: str | None
    title: str
    location_text: str
    # The Provider's text and structured fields, flattened to text for storage.
    source_content: str
    canonical_source_url: str
    apply_url: str | None
    posted_at: date | None
    updated_at: date | None


class MalformedRecord(NamedTuple):
    """A Provider record the Adapter omitted (3.5)."""

    reason: str  # "missing_title" | "missing_canonical_url"


class FetchResult(NamedTuple):
    jobs: list[ExternalSourceJob]
    malformed: list[MalformedRecord]


class SourceConfig(NamedTuple):
    source_id: uuid.UUID
    provider: Provider
    source_identifier: str
    company_display_name: str


class MalformedResponse(Exception):
    """The Provider's body cannot be parsed as its format (7.6). No retry."""


class ExternalJobSourceAdapter(Protocol):
    async def fetch_open_jobs(
        self, source_config: SourceConfig, *, fetcher: SafeFetcher
    ) -> FetchResult: ...


class ProviderNotAvailable(Exception):
    """No Adapter exists for the Provider, or ``fixture`` outside dev."""


def get_adapter(
    provider: Provider,
    app_env: str,
    adapters: Mapping[Provider, ExternalJobSourceAdapter],
) -> ExternalJobSourceAdapter:
    """The Adapter for ``provider``; raises for a Provider with none, or ``fixture``
    outside dev."""
    if provider is Provider.FIXTURE and app_env != DEV_APP_ENV:
        raise ProviderNotAvailable("The fixture provider is available only in development.")
    adapter = adapters.get(provider)
    if adapter is None:
        raise ProviderNotAvailable("No adapter exists for this provider.")
    return adapter
