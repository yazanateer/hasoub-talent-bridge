"""Cross-source and existing-job duplicates (external-job-feed Requirement 12).

A Review_Item is compared with the current version of every External_Job of the same
External_Company in another Source, and with every non-Closed Job whose company
name equals the External_Company's display name (12.1). Only the company, the
normalized title, the location, the Canonical_Source_URL, the Apply_URL and
``pg_trgm`` description similarity are used; never AI similarity.

``classify`` is a pure, symmetric function of two records and their description
similarity, so the same inputs give the same flag on every run and in either order
(12.7):

- ``strong``: equal title and location with similarity at or above the strong
  threshold, or an equal Canonical_Source_URL or Apply_URL (12.2);
- ``possible``: otherwise, at least two of equal title, equal location and
  similarity at or above the lower threshold (12.3).

A flag is a marker only: no compared record is changed, merged, hidden, deleted or
rejected (12.4).
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import func, literal, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.duplicate_flag import DuplicateFlag
from app.models.enums import DuplicateOtherKind, DuplicateStrength, JobStatus
from app.models.external_job import ExternalJob
from app.models.external_job_version import ExternalJobVersion
from app.models.job import Job
from app.services.identity_dedupe import normalize_url


@dataclass(frozen=True)
class DuplicateRecord:
    """What duplicate detection may see of one job."""

    title: str
    location: str
    canonical_url: str | None
    apply_url: str | None


@dataclass(frozen=True)
class Thresholds:
    strong: float = 0.85
    possible: float = 0.5


@dataclass(frozen=True)
class DuplicateMatch:
    strength: DuplicateStrength
    other_kind: DuplicateOtherKind
    other_id: uuid.UUID
    signals: tuple[str, ...]


def fold(text: str | None) -> str:
    return " ".join((text or "").split()).casefold()


def _urls(record: DuplicateRecord) -> set[str]:
    return {normalize_url(u) for u in (record.canonical_url, record.apply_url) if u}


def classify(
    a: DuplicateRecord, b: DuplicateRecord, similarity: float, thresholds: Thresholds
) -> tuple[DuplicateStrength | None, tuple[str, ...]]:
    """The strength and the matched signals for one pair. Pure and symmetric."""
    title = bool(fold(a.title)) and fold(a.title) == fold(b.title)
    location = fold(a.location) == fold(b.location)
    a_canonical = normalize_url(a.canonical_url) if a.canonical_url else None
    b_canonical = normalize_url(b.canonical_url) if b.canonical_url else None
    canonical = a_canonical is not None and a_canonical == b_canonical
    # An equal Apply_URL: the application link of one equals a link of the other.
    apply = bool(_urls(a) & _urls(b)) and not canonical
    signals: list[str] = []
    if title:
        signals.append("title")
    if location:
        signals.append("location")
    if similarity >= thresholds.possible:
        signals.append("description")
    if canonical:
        signals.append("canonical_url")
    if apply:
        signals.append("apply_url")
    if canonical or apply or (title and location and similarity >= thresholds.strong):
        return DuplicateStrength.STRONG, tuple(signals)
    weak = sum((title, location, similarity >= thresholds.possible))
    if weak >= 2:
        return DuplicateStrength.POSSIBLE, tuple(signals)
    return None, ()


def _latest_versions() -> Any:
    """The current version of every External_Job, as a subquery."""
    return (
        select(ExternalJobVersion)
        .ext(distinct_on(ExternalJobVersion.external_job_id))
        .order_by(
            ExternalJobVersion.external_job_id,
            ExternalJobVersion.created_at.desc(),
            ExternalJobVersion.id.desc(),
        )
        .subquery()
    )


async def find_duplicates(
    db: AsyncSession,
    *,
    company_id: uuid.UUID,
    company_display_name: str,
    source_id: uuid.UUID,
    record: DuplicateRecord,
    description: str,
    exclude_external_job_id: uuid.UUID,
    thresholds: Thresholds,
) -> list[DuplicateMatch]:
    """Every record ``record`` may duplicate, strongest first, then by id."""
    matches: list[DuplicateMatch] = []
    latest = _latest_versions()
    other_description = func.coalesce(
        latest.c.normalized_job["description"]["value"].astext, latest.c.source_content, ""
    )
    rows = await db.execute(
        select(
            ExternalJob.id,
            func.coalesce(latest.c.normalized_job["title"]["value"].astext, latest.c.title),
            func.coalesce(
                latest.c.normalized_job["location"]["value"].astext, latest.c.location_text
            ),
            latest.c.canonical_source_url,
            latest.c.apply_url,
            func.similarity(other_description, literal(description)),
        )
        .join(latest, latest.c.external_job_id == ExternalJob.id)
        .where(
            ExternalJob.external_company_id == company_id,
            ExternalJob.external_source_id != source_id,
            ExternalJob.id != exclude_external_job_id,
        )
    )
    for other_id, title, location, canonical, apply, similarity in rows:
        other = DuplicateRecord(title or "", location or "", canonical, apply)
        strength, signals = classify(record, other, float(similarity or 0), thresholds)
        if strength is not None:
            matches.append(
                DuplicateMatch(strength, DuplicateOtherKind.EXTERNAL_JOB, other_id, signals)
            )

    job_rows = await db.execute(
        select(
            Job.id,
            Job.title,
            Job.location,
            Job.application_link,
            func.similarity(Job.description, literal(description)),
        ).where(
            Job.status != JobStatus.CLOSED,
            func.lower(func.btrim(Job.company_name)) == fold(company_display_name),
        )
    )
    for job_id, title, location, link, similarity in job_rows:
        other = DuplicateRecord(title, location, None, link)
        strength, signals = classify(record, other, float(similarity or 0), thresholds)
        if strength is not None:
            matches.append(DuplicateMatch(strength, DuplicateOtherKind.JOB, job_id, signals))
    order = {DuplicateStrength.STRONG: 0, DuplicateStrength.POSSIBLE: 1}
    return sorted(matches, key=lambda m: (order[m.strength], str(m.other_id)))


def flag_rows(
    version_id: uuid.UUID, matches: Sequence[DuplicateMatch], now: datetime
) -> list[DuplicateFlag]:
    """The DuplicateFlag rows to store for ``version_id``. Nothing else is touched."""
    return [
        DuplicateFlag(
            id=uuid.uuid4(),
            external_job_version_id=version_id,
            strength=m.strength,
            other_kind=m.other_kind,
            other_id=m.other_id,
            signals=list(m.signals),
            created_at=now,
        )
        for m in matches
    ]
