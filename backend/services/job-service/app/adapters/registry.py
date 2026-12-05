"""The Provider_Allowlist: one literal mapping from Provider to Adapter (external-job-feed
2.4, 3.6, 3.7). Adding a Provider means one Adapter file, one entry here and one
fixtures directory; nothing in ingestion, review or the Frontend changes.
"""

from collections.abc import Mapping
from types import MappingProxyType

from app.adapters.base import ExternalJobSourceAdapter
from app.adapters.fixture import FixtureAdapter, resolve_fixtures_dir
from app.adapters.greenhouse import GreenhouseAdapter
from app.models.enums import Provider


def build_adapters(*, fixtures_dir: str = "bundled") -> Mapping[Provider, ExternalJobSourceAdapter]:
    adapters: dict[Provider, ExternalJobSourceAdapter] = {
        Provider.GREENHOUSE: GreenhouseAdapter(),
        # Registered for local development; refused outside APP_ENV=dev (2.7).
        Provider.FIXTURE: FixtureAdapter(resolve_fixtures_dir(fixtures_dir)),
    }
    return MappingProxyType(adapters)
