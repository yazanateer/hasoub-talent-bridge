"""The ``fixture`` Provider: recorded jobs read from local JSON (external-job-feed 2.7,
3.6, 26.1). For local development and tests only; ``get_adapter`` refuses it outside
``APP_ENV=dev``. It makes no network request.

A fixture is ``<fixtures_dir>/<source_identifier>.json`` holding
``{"jobs": [{"id", "title", "location", "url", "apply_url", "posted", "updated",
"content"}]}``. The identifier is a plain name (``external_source_rules``), so it can
never point outside the directory.
"""

import json
from datetime import date
from pathlib import Path
from typing import Any

from app.adapters.base import (
    ExternalSourceJob,
    FetchResult,
    MalformedRecord,
    MalformedResponse,
    SourceConfig,
)
from app.clients.safe_fetch import SafeFetcher
from app.models.enums import Provider
from app.services.external_source_rules import source_identifier_error

BUNDLED_FIXTURES_DIR = Path(__file__).resolve().parent / "fixture_data"


def resolve_fixtures_dir(setting: str) -> Path:
    """``bundled`` (or empty) is the set shipped with the service."""
    text = setting.strip()
    return BUNDLED_FIXTURES_DIR if text in ("", "bundled") else Path(text)


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _date(value: Any) -> date | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


class FixtureAdapter:
    def __init__(self, fixtures_dir: Path) -> None:
        self._dir = fixtures_dir

    async def fetch_open_jobs(
        self, source_config: SourceConfig, *, fetcher: SafeFetcher
    ) -> FetchResult:
        del fetcher  # recorded data; nothing is fetched
        if source_identifier_error(Provider.FIXTURE, source_config.source_identifier):
            raise MalformedResponse("The fixture name is not valid.")
        path = self._dir / f"{source_config.source_identifier}.json"
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            payload = {"jobs": []}
        except (OSError, ValueError) as exc:
            raise MalformedResponse("The fixture could not be parsed.") from exc
        records = payload.get("jobs") if isinstance(payload, dict) else None
        if not isinstance(records, list):
            raise MalformedResponse("The fixture has no job list.")
        return parse_records(records)


def parse_records(records: list[Any]) -> FetchResult:
    jobs: list[ExternalSourceJob] = []
    malformed: list[MalformedRecord] = []
    for record in records:
        if not isinstance(record, dict):
            malformed.append(MalformedRecord("not_an_object"))
            continue
        title = _text(record.get("title"))
        url = _text(record.get("url"))
        if not title:
            malformed.append(MalformedRecord("missing_title"))
            continue
        if not url:
            malformed.append(MalformedRecord("missing_canonical_url"))
            continue
        job_id = record.get("id")
        jobs.append(
            ExternalSourceJob(
                provider_job_id=str(job_id) if job_id not in (None, "") else None,
                title=title,
                location_text=_text(record.get("location")),
                source_content=_text(record.get("content")),
                canonical_source_url=url,
                apply_url=_text(record.get("apply_url")) or None,
                posted_at=_date(record.get("posted")),
                updated_at=_date(record.get("updated")),
            )
        )
    return FetchResult(jobs, malformed)
