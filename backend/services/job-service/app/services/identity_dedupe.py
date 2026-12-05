"""Identity, content hashing and the idempotent upsert (external-job-feed Requirements 8.2,
8.3, 9).

Same-source identity is decided by data, never by AI similarity (9.3):

1. the Provider job id, when the Provider gives one (9.1);
2. else the normalized Canonical_Source_URL (9.2);
3. else, when the URL is not usable, a digest of company, title and location.

``uq_external_job_source_key`` makes the key unique per Source, and
``upsert_external_job`` writes with ``INSERT ... ON CONFLICT DO UPDATE``: two
overlapping runs resolve to one row, the second write updating the first (9.8).
The row stays locked until the Source's transaction ends, so a second run reads the
first one's version when it continues.

A read whose content hash equals the current version's creates no version and makes
no Normalization call (9.5).
"""

import hashlib
import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import literal_column, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.base import ExternalSourceJob
from app.models.enums import NormalizationStatus, Presence, ReviewKind, ReviewStatus
from app.models.external_job import ExternalJob
from app.models.external_job_version import ExternalJobVersion
from app.services.external_source_rules import url_shape_error

KEY_MAX = 512
_DANGEROUS_ELEMENTS = re.compile(
    r"<(script|style|iframe|object|embed|noscript|template)\b[^>]*>.*?</\1\s*>",
    re.IGNORECASE | re.S,
)
_DANGEROUS_OPEN = re.compile(
    r"<(?:script|style|iframe|object|embed|noscript|template|link|meta|base)\b[^>]*>",
    re.IGNORECASE,
)
_EVENT_ATTRIBUTE = re.compile(r"\s+on[a-z]+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", re.IGNORECASE)
_SCRIPT_URL = re.compile(r"(?:java|vb)script\s*:", re.IGNORECASE)
_TRACKING_PARAM = re.compile(r"^(utm_[a-z]+|fbclid|gclid|mc_[a-z]+|ref|source)$", re.IGNORECASE)


class UpsertOutcome(StrEnum):
    NEW = "new"
    CHANGED = "changed"
    UNCHANGED = "unchanged"


@dataclass(frozen=True)
class SanitizedContent:
    content: str
    truncated: bool


@dataclass(frozen=True)
class UpsertResult:
    job: ExternalJob
    outcome: UpsertOutcome
    # The version created for a new or changed read; the current one when unchanged.
    version: ExternalJobVersion | None
    # The version that was current before this read (None for a new job).
    previous: ExternalJobVersion | None


def _fold(value: str) -> str:
    return " ".join(value.split()).casefold()


def normalize_url(url: str) -> str:
    """Scheme and host lower-cased, default port, fragment and tracking parameters
    dropped, query sorted, trailing slash removed: one form per job page."""
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    port = parts.port
    if port is not None and not (
        (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
    ):
        host = f"{host}:{port}"
    query = urlencode(
        sorted(
            (k, v)
            for k, v in parse_qsl(parts.query, keep_blank_values=True)
            if not _TRACKING_PARAM.match(k)
        )
    )
    path = parts.path.rstrip("/") or ""
    return urlunsplit((scheme, host, path, query, ""))


def _digest(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


def compute_identity_key(job: ExternalSourceJob, *, company_display_name: str) -> str:
    """The three-tier identity of Requirement 9.1/9.2, at most 512 characters."""
    if job.provider_job_id and job.provider_job_id.strip():
        key = f"id:{job.provider_job_id.strip()}"
        return key if len(key) <= KEY_MAX else f"id-sha256:{_digest(key)}"
    if url_shape_error(job.canonical_source_url) is None:
        key = f"url:{normalize_url(job.canonical_source_url)}"
        return key if len(key) <= KEY_MAX else f"url-sha256:{_digest(key)}"
    return "digest:" + _digest(
        _fold(company_display_name), _fold(job.title), _fold(job.location_text)
    )


def sanitize_source_content(raw: str, *, max_bytes: int) -> SanitizedContent:
    """The source as received, minus executable markup, at most ``max_bytes`` (8.3)."""
    text = _DANGEROUS_ELEMENTS.sub(" ", raw)
    text = _DANGEROUS_OPEN.sub(" ", text)
    text = _EVENT_ATTRIBUTE.sub("", text)
    text = _SCRIPT_URL.sub("blocked:", text)
    text = text.replace("\x00", "")
    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return SanitizedContent(text, False)
    return SanitizedContent(encoded[:max_bytes].decode("utf-8", "ignore"), True)


def content_hash(job: ExternalSourceJob, content: SanitizedContent) -> str:
    """sha256 over the fields a Provider can change; dates the Provider bumps without
    changing the job are left out, so they never create a version."""
    return _digest(
        _fold(job.title),
        _fold(job.location_text),
        normalize_url(job.canonical_source_url),
        normalize_url(job.apply_url) if job.apply_url else "",
        " ".join(content.content.split()),
    )


async def current_version(
    db: AsyncSession, external_job_id: uuid.UUID
) -> ExternalJobVersion | None:
    return await db.scalar(
        select(ExternalJobVersion)
        .where(ExternalJobVersion.external_job_id == external_job_id)
        .order_by(ExternalJobVersion.created_at.desc(), ExternalJobVersion.id.desc())
        .limit(1)
    )


async def upsert_external_job(
    db: AsyncSession,
    *,
    source_id: uuid.UUID,
    company_id: uuid.UUID,
    company_display_name: str,
    job: ExternalSourceJob,
    run_id: uuid.UUID,
    now: datetime,
    max_content_bytes: int,
) -> UpsertResult:
    """Insert or touch the External_Job for ``job`` and add a version when its content
    is new or changed. Runs in the caller's (the Source's) transaction."""
    key = compute_identity_key(job, company_display_name=company_display_name)
    statement: Any = (
        insert(ExternalJob)
        .values(
            id=uuid.uuid4(),
            external_source_id=source_id,
            external_company_id=company_id,
            provider_job_key=key,
            presence=Presence.LISTED.value,
            missing_streak=0,
            first_seen_at=now,
            last_seen_at=now,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_update(
            constraint="uq_external_job_source_key",
            set_={"last_seen_at": now, "updated_at": now},
        )
        .returning(ExternalJob.id, literal_column("(xmax = 0)").label("inserted"))
    )
    row = (await db.execute(statement)).one()
    external_job = await db.get(ExternalJob, row.id, populate_existing=True)
    assert external_job is not None
    sanitized = sanitize_source_content(job.source_content, max_bytes=max_content_bytes)
    digest = content_hash(job, sanitized)
    previous = None if row.inserted else await current_version(db, external_job.id)
    content_deleted = previous is not None and previous.source_content is None
    if previous is not None and previous.content_hash == digest and not content_deleted:
        return UpsertResult(external_job, UpsertOutcome.UNCHANGED, previous, previous)
    version = ExternalJobVersion(
        id=uuid.uuid4(),
        external_job_id=external_job.id,
        ingestion_run_id=run_id,
        title=job.title[:500],
        location_text=job.location_text[:500],
        canonical_source_url=job.canonical_source_url,
        apply_url=job.apply_url,
        posted_at=job.posted_at,
        updated_at_source=job.updated_at,
        source_content=sanitized.content,
        source_content_truncated=sanitized.truncated,
        content_hash=digest,
        normalization_status=NormalizationStatus.PENDING,
        normalization_attempts=0,
        normalized_job=None,
        # Not in the Review_Queue until normalized (10.12); the decision state is
        # assigned after Normalization by material_change.assign_review_state.
        review_status=ReviewStatus.PENDING_REVIEW,
        # A job returning from Expired comes back as a new Review_Item (14.8); the kind
        # is stored now so a Normalization retry in a later run still sees it.
        review_kind=ReviewKind.NEW if external_job.presence is Presence.EXPIRED else None,
        presence=external_job.presence,
        created_at=now,
    )
    db.add(version)
    await db.flush()
    outcome = UpsertOutcome.NEW if previous is None else UpsertOutcome.CHANGED
    return UpsertResult(external_job, outcome, version, previous)
