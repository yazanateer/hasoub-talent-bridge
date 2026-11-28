"""Scoped job reads: keyset pagination over (created_at, id), filters, no totals.

Every query is restricted by the caller's ``JobScope`` first; filters can only
narrow it (referrers-and-jobs 16.4, 16.5). A job outside the scope is reported
exactly like a missing one.
"""

import base64
import binascii
import json
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import ColumnElement, exists, not_, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    EmploymentType,
    JobSource,
    JobStatus,
    Seniority,
)
from app.models.job import Job
from app.models.job_skill import JobSkill
from app.services.errors import NotFound, ValidationFailed
from app.services.job_rules import JobScope, open_predicate

MAX_QUERY_LENGTH = 100


@dataclass(frozen=True)
class JobFilters:
    """Optional narrowing filters. Each endpoint exposes only the ones it allows."""

    status: JobStatus | None = None
    source: JobSource | None = None
    is_open: bool | None = None
    posted_by: uuid.UUID | None = None
    employment_type: EmploymentType | None = None
    seniority: Seniority | None = None
    is_remote: bool | None = None
    q: str | None = None


@dataclass(frozen=True)
class PageRequest:
    limit: int = DEFAULT_PAGE_SIZE
    cursor: str | None = None


@dataclass(frozen=True)
class JobPage:
    items: list[Job]
    next_cursor: str | None


def encode_cursor(job: Job) -> str:
    raw = json.dumps({"c": job.created_at.isoformat(), "i": str(job.id)}, separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    """The (created_at, id) position after which the next page starts; 422 on ``cursor``."""
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode()))
        created_at = datetime.fromisoformat(data["c"])
        if created_at.tzinfo is None:
            raise ValueError("naive timestamp")
        return created_at, uuid.UUID(data["i"])
    except (ValueError, KeyError, TypeError, binascii.Error, json.JSONDecodeError) as exc:
        raise ValidationFailed(["cursor"], "The cursor is not valid.") from exc


def escape_like(text: str) -> str:
    """Escape LIKE metacharacters so ``%``, ``_`` and ``\\`` match literally."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def filter_clauses(filters: JobFilters, scope: JobScope) -> list[ColumnElement[bool]]:
    clauses: list[ColumnElement[bool]] = []
    if filters.status is not None:
        clauses.append(Job.status == filters.status)
    if filters.source is not None:
        clauses.append(Job.source == filters.source)
    if filters.is_open is not None:
        predicate = open_predicate(scope.today)
        clauses.append(predicate if filters.is_open else not_(predicate))
    if filters.posted_by is not None:
        clauses.append(Job.posted_by == filters.posted_by)
    if filters.employment_type is not None:
        clauses.append(Job.employment_type == filters.employment_type)
    if filters.seniority is not None:
        clauses.append(Job.seniority == filters.seniority)
    if filters.is_remote is not None:
        clauses.append(Job.is_remote == filters.is_remote)
    if filters.q is not None and filters.q.strip():
        q = filters.q.strip()
        if len(q) > MAX_QUERY_LENGTH:
            raise ValidationFailed(["q"], f"The search text must be at most {MAX_QUERY_LENGTH}.")
        pattern = f"%{escape_like(q)}%"
        skill_match = exists().where(
            JobSkill.job_id == Job.id, JobSkill.name.ilike(pattern, escape="\\")
        )
        clauses.append(
            or_(
                Job.title.ilike(pattern, escape="\\"),
                Job.company_name.ilike(pattern, escape="\\"),
                skill_match,
            )
        )
    return clauses


class JobQueryService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def list_jobs(
        self,
        *,
        scope: JobScope,
        filters: JobFilters,
        page: PageRequest,
        extra: Sequence[ColumnElement[bool]] = (),
    ) -> JobPage:
        """One page ordered ``created_at DESC, id DESC``; ``next_cursor`` is None at the end.

        ``extra`` clauses can only narrow the scope further.
        """
        if not 1 <= page.limit <= MAX_PAGE_SIZE:
            raise ValidationFailed(["limit"], f"The page size must be 1 to {MAX_PAGE_SIZE}.")
        query = select(Job).where(scope.to_sql(), *filter_clauses(filters, scope), *extra)
        if page.cursor is not None:
            created_at, job_id = decode_cursor(page.cursor)
            query = query.where(tuple_(Job.created_at, Job.id) < tuple_(created_at, job_id))
        query = query.order_by(Job.created_at.desc(), Job.id.desc()).limit(page.limit + 1)
        rows = list((await self._db.scalars(query)).all())
        items = rows[: page.limit]
        next_cursor = encode_cursor(items[-1]) if len(rows) > page.limit else None
        return JobPage(items=items, next_cursor=next_cursor)

    async def read(self, *, scope: JobScope, job_id: uuid.UUID) -> Job:
        job = await self._db.scalar(select(Job).where(Job.id == job_id, scope.to_sql()))
        if job is None:
            raise NotFound()
        return job

    async def read_many(self, *, scope: JobScope, job_ids: Sequence[uuid.UUID]) -> list[Job]:
        if not job_ids:
            return []
        rows = await self._db.scalars(select(Job).where(Job.id.in_(job_ids), scope.to_sql()))
        return list(rows.all())
