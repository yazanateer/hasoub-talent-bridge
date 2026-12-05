"""Greenhouse public job-board API (external-job-feed 3.2, 3.6, 4.1).

``GET https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs?content=true``.
The host is fixed here; the board token is data in the path, URL-quoted, never a
host (4.1). Every request goes through the injected ``SafeFetcher``. All
Greenhouse-specific parsing and mapping stays in this module (3.2).
"""

import html
import json
from datetime import date, datetime
from typing import Any
from urllib.parse import quote

from app.adapters.base import (
    ExternalSourceJob,
    FetchResult,
    MalformedRecord,
    MalformedResponse,
    SourceConfig,
)
from app.clients.safe_fetch import FetchFailed, SafeFetcher

GREENHOUSE_API_HOST = "boards-api.greenhouse.io"


def board_jobs_url(board_token: str) -> str:
    return (
        f"https://{GREENHOUSE_API_HOST}/v1/boards/{quote(board_token, safe='')}/jobs?content=true"
    )


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _date(value: Any) -> date | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value).date()
    except ValueError:
        return None


def _names(items: Any) -> list[str]:
    if not isinstance(items, list):
        return []
    return [
        _text(item.get("name")) for item in items if isinstance(item, dict) and item.get("name")
    ]


def _source_content(record: dict[str, Any], title: str, location: str) -> str:
    """Greenhouse's text and structured fields, flattened to text for storage.

    ``content`` is HTML escaped as entities; it is unescaped here and stripped of
    executable markup later, when stored (8.3).
    """
    lines = [title]
    if location:
        lines.append(f"Location: {location}")
    departments = _names(record.get("departments"))
    if departments:
        lines.append("Departments: " + ", ".join(departments))
    offices = _names(record.get("offices"))
    if offices:
        lines.append("Offices: " + ", ".join(offices))
    metadata = record.get("metadata")
    if isinstance(metadata, list):
        for item in metadata:
            if not isinstance(item, dict):
                continue
            name, value = _text(item.get("name")), item.get("value")
            if name and isinstance(value, str | int | float) and str(value).strip():
                lines.append(f"{name}: {value}")
    content = html.unescape(_text(record.get("content")))
    if content:
        lines.extend(["", content])
    return "\n".join(lines)


def parse_board(body: bytes) -> FetchResult:
    try:
        payload = json.loads(body)
    except ValueError as exc:
        raise MalformedResponse("The provider's response could not be parsed.") from exc
    records = payload.get("jobs") if isinstance(payload, dict) else None
    if not isinstance(records, list):
        raise MalformedResponse("The provider's response has no job list.")
    jobs: list[ExternalSourceJob] = []
    malformed: list[MalformedRecord] = []
    for record in records:
        if not isinstance(record, dict):
            malformed.append(MalformedRecord("not_an_object"))
            continue
        title = _text(record.get("title"))
        url = _text(record.get("absolute_url"))
        if not title:
            malformed.append(MalformedRecord("missing_title"))
            continue
        if not url:
            malformed.append(MalformedRecord("missing_canonical_url"))
            continue
        location_obj = record.get("location")
        location = _text(location_obj.get("name")) if isinstance(location_obj, dict) else ""
        job_id = record.get("id")
        jobs.append(
            ExternalSourceJob(
                provider_job_id=str(job_id) if isinstance(job_id, int | str) and job_id else None,
                title=title,
                location_text=location,
                source_content=_source_content(record, title, location),
                canonical_source_url=url,
                # Greenhouse's job page is also where one applies.
                apply_url=None,
                posted_at=_date(record.get("first_published")),
                updated_at=_date(record.get("updated_at")),
            )
        )
    return FetchResult(jobs, malformed)


class GreenhouseAdapter:
    async def fetch_open_jobs(
        self, source_config: SourceConfig, *, fetcher: SafeFetcher
    ) -> FetchResult:
        response = await fetcher.get(board_jobs_url(source_config.source_identifier))
        if response.status != 200:
            raise FetchFailed("The provider answered with an unexpected status.")
        return parse_board(response.body)
