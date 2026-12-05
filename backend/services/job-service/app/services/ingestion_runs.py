"""Ingestion_Run and Source_Run records, Source selection and the run outcome
(external-job-feed Requirements 2.3, 2.8, 4.10, 5.1, 6.1, 7.1-7.3, 7.8, 21.5).

Error categories and messages come from ``ERROR_MESSAGES`` only: fixed words and
fixed sentences, never source content, a credential or an internal address (7.3).
"""

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.base import DEV_APP_ENV
from app.models.enums import IngestionRunOutcome, IngestionTrigger, Provider, SourceRunOutcome
from app.models.external_company import ExternalCompany
from app.models.external_source import ExternalSource
from app.models.ingestion_run import IngestionRun
from app.models.source_approval import SourceApproval
from app.models.source_run import COUNT_COLUMNS, SourceRun

# The only error words a Source_Run can store (7.3).
ERROR_MESSAGES: dict[str, str] = {
    "blocked_url": "The URL is not allowed.",
    "blocked_by_robots": "The page's robots.txt does not allow reading it.",
    "rate_limited": "The provider asked to slow down for longer than the time budget.",
    "access_denied": "The provider refused access.",
    "malformed_response": "The provider's response could not be parsed.",
    "response_too_large": "The provider's response is larger than allowed.",
    "request_limit": "The per-source request limit was reached.",
    "too_many_redirects": "The provider redirected too many times.",
    "failed": "The provider could not be read.",
    "provider_not_available": "No adapter can read this provider here.",
    "not_approved": "The source has no approval.",
    "database_error": "The source's changes could not be saved.",
    "internal_error": "The source could not be processed.",
    "suspicious": "Fewer jobs than expected were returned; presence was left unchanged.",
}

# A run that did not read the Source; neither a success nor a failure (7.8).
SKIPPED = frozenset({SourceRunOutcome.SKIPPED_NOT_APPROVED, SourceRunOutcome.BLOCKED_BY_ROBOTS})
SUCCEEDED = frozenset({SourceRunOutcome.SUCCEEDED, SourceRunOutcome.SUSPICIOUS})


@dataclass
class SourceRunCounts:
    fetched: int = 0
    malformed: int = 0
    new: int = 0
    changed: int = 0
    unchanged: int = 0
    pending_review: int = 0
    missing: int = 0
    expired: int = 0


@dataclass
class SourceRunRecord:
    """A Source_Run before it is written."""

    source_id: uuid.UUID
    outcome: SourceRunOutcome
    started_at: datetime
    ended_at: datetime
    counts: SourceRunCounts = field(default_factory=SourceRunCounts)
    error_category: str | None = None

    @property
    def error_message(self) -> str | None:
        if self.error_category is None:
            return None
        return ERROR_MESSAGES.get(self.error_category, ERROR_MESSAGES["internal_error"])


@dataclass(frozen=True)
class DueSource:
    source_id: uuid.UUID
    company_id: uuid.UUID
    company_display_name: str
    provider: Provider
    source_identifier: str
    approved: bool


def start_run(
    *, trigger: IngestionTrigger, actor_id: uuid.UUID | None, now: datetime
) -> IngestionRun:
    """A new Ingestion_Run row (7.1); the account is kept only for a manual run."""
    return IngestionRun(
        id=uuid.uuid4(),
        trigger=trigger,
        started_by=actor_id if trigger is IngestionTrigger.MANUAL else None,
        started_at=now,
    )


def source_run_row(run_id: uuid.UUID, record: SourceRunRecord) -> SourceRun:
    category = record.error_category
    if category is not None and category not in ERROR_MESSAGES:
        category = "internal_error"
    return SourceRun(
        id=uuid.uuid4(),
        ingestion_run_id=run_id,
        external_source_id=record.source_id,
        outcome=record.outcome,
        started_at=record.started_at,
        ended_at=record.ended_at,
        error_category=category,
        error_message=ERROR_MESSAGES[category] if category else None,
        **{name: getattr(record.counts, name) for name in COUNT_COLUMNS},
    )


def run_outcome(outcomes: Iterable[SourceRunOutcome]) -> IngestionRunOutcome:
    """``succeeded`` when every Source_Run succeeded or was skipped; ``failed`` when
    every attempted one failed; ``partial`` otherwise (7.8)."""
    attempted = [o for o in outcomes if o not in SKIPPED]
    failed = [o for o in attempted if o not in SUCCEEDED]
    if not failed:
        return IngestionRunOutcome.SUCCEEDED
    if len(failed) == len(attempted):
        return IngestionRunOutcome.FAILED
    return IngestionRunOutcome.PARTIAL


def effective_interval_hours(source_hours: float, setting_hours: float, app_env: str) -> float:
    """The larger of the Source's and the service's interval; never under 1 hour
    outside dev (4.10, 4.11)."""
    hours = max(source_hours, setting_hours)
    return hours if app_env == DEV_APP_ENV else max(hours, 1.0)


async def due_sources(
    db: AsyncSession,
    *,
    now: datetime,
    min_interval_hours: float,
    app_env: str,
    source_id: uuid.UUID | None = None,
) -> Sequence[DueSource]:
    """Enabled, not removed Sources whose minimum interval has passed since their last
    read, oldest first; only ``source_id`` when given (2.3, 4.10, 5.1, 6.1). A skipped
    run is not a read and does not start the interval."""
    last_read = (
        select(
            SourceRun.external_source_id.label("source_id"),
            func.max(SourceRun.started_at).label("last_read"),
        )
        .where(SourceRun.outcome.not_in(tuple(SKIPPED)))
        .group_by(SourceRun.external_source_id)
        .subquery()
    )
    approved = select(SourceApproval.id).where(
        SourceApproval.external_source_id == ExternalSource.id
    )
    statement = (
        select(
            ExternalSource, ExternalCompany.display_name, last_read.c.last_read, approved.exists()
        )
        .join(ExternalCompany, ExternalCompany.id == ExternalSource.external_company_id)
        .outerjoin(last_read, last_read.c.source_id == ExternalSource.id)
        .where(ExternalSource.enabled.is_(True), ExternalSource.removed_at.is_(None))
        .order_by(last_read.c.last_read.asc().nulls_first(), ExternalSource.id)
    )
    if source_id is not None:
        statement = statement.where(ExternalSource.id == source_id)
    due: list[DueSource] = []
    for source, company_name, last, has_approval in (await db.execute(statement)).all():
        hours = effective_interval_hours(source.min_interval_hours, min_interval_hours, app_env)
        if last is not None and now - last < timedelta(hours=hours):
            continue
        due.append(
            DueSource(
                source_id=source.id,
                company_id=source.external_company_id,
                company_display_name=company_name,
                provider=source.provider,
                source_identifier=source.source_identifier,
                # A fixture Source needs no approval (2.8).
                approved=bool(has_approval) or source.provider is Provider.FIXTURE,
            )
        )
    return due
