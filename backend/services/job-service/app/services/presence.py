"""Presence: Listed, Missing and Expired (external-job-feed Requirement 14; 7.10, 7.11,
21.3).

``apply_successful_read`` is called once per Source_Run that succeeded and was not
``suspicious``; a failed or suspicious run never calls it, so Presence is left
unchanged (7.10, 7.11). For the Source's External_Jobs:

- returned: the missing streak resets; ``Missing`` becomes ``Listed`` with nothing
  else changed (14.7); ``Expired`` becomes ``Listed`` (its new version, if any, was
  created by the upsert as a new Review_Item, 14.8);
- absent: the streak grows; ``Listed`` becomes ``Missing``, and at
  Missing_Threshold consecutive absences the job becomes ``Expired`` (14.1, 14.2);
- a closing date the source states that is before today: ``Expired`` (14.3).

Every Presence change appends one ``ExternalJobPresenceHistory`` row and is copied
onto the job's versions, so an expired pending version leaves the Review_Queue and
stays in history (14.4). Reaching ``Expired`` closes an open Linked_Job through
the existing close transition with the System_Actor and reason ``Expired``
(14.5); a Listed approved job with no stated closing date keeps its Linked_Job's
expiry date at least the configured number of days ahead through the existing
Job edit rules (14.6). Nothing is ever deleted (14.9).
"""

import uuid
from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import SYSTEM_ACTOR_ID, JobStatus, Presence
from app.models.external_job import ExternalJob
from app.models.external_job_history import ExternalJobPresenceHistory
from app.models.external_job_version import ExternalJobVersion
from app.models.job import Job
from app.schemas.job_input import JobPatchIn
from app.services.identity_dedupe import current_version
from app.services.job_rules import JobScope
from app.services.job_transitions import ActorKind
from app.services.jobs import Actor, JobService

SYSTEM = Actor(account_id=SYSTEM_ACTOR_ID, kind=ActorKind.SYSTEM)
_OPEN_STATUSES = (JobStatus.OPEN, JobStatus.PAUSED)


@dataclass
class PresenceCounts:
    missing: int = 0
    expired: int = 0
    relisted: int = 0
    linked_jobs_closed: int = 0
    linked_jobs_extended: int = 0
    expired_job_ids: list[uuid.UUID] = field(default_factory=list)


def stated_closing_date(version: ExternalJobVersion | None) -> date | None:
    """The closing date the source states, from the version's Normalized_Job."""
    if version is None or not version.normalized_job:
        return None
    value = (version.normalized_job.get("closing_date") or {}).get("value")
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


async def set_presence(
    db: AsyncSession,
    job: ExternalJob,
    target: Presence,
    *,
    run_id: uuid.UUID | None,
    now: datetime,
) -> bool:
    """Move ``job`` to ``target`` with its history row; False when already there."""
    if job.presence is target:
        return False
    db.add(
        ExternalJobPresenceHistory(
            external_job_id=job.id,
            from_presence=job.presence,
            to_presence=target,
            ingestion_run_id=run_id,
            created_at=now,
        )
    )
    job.presence = target
    job.updated_at = now
    await db.execute(
        update(ExternalJobVersion)
        .where(ExternalJobVersion.external_job_id == job.id)
        .values(presence=target)
        .execution_options(synchronize_session="fetch")
    )
    return True


async def _linked_open_job(db: AsyncSession, job: ExternalJob) -> Job | None:
    if job.linked_job_id is None:
        return None
    linked = await db.get(Job, job.linked_job_id)
    return linked if linked is not None and linked.status in _OPEN_STATUSES else None


async def close_linked_job(db: AsyncSession, job: ExternalJob, *, now: datetime) -> bool:
    """Close the open Linked_Job of an expired External_Job (14.5)."""
    linked = await _linked_open_job(db, job)
    if linked is None:
        return False
    await JobService(db, clock=lambda: now).change_status(
        actor=SYSTEM,
        scope=JobScope(today=now.date()),
        job_id=linked.id,
        target=JobStatus.CLOSED,
        commit=False,
    )
    return True


async def keep_expiry_floor(
    db: AsyncSession, job: ExternalJob, *, now: datetime, floor_days: int
) -> bool:
    """Keep the Linked_Job of a Listed job with no stated closing date open at least
    ``floor_days`` ahead, through the existing Job edit rules (14.6)."""
    if job.presence is not Presence.LISTED:
        return False
    linked = await _linked_open_job(db, job)
    if linked is None:
        return False
    if stated_closing_date(await current_version(db, job.id)) is not None:
        return False
    floor = now.date() + timedelta(days=floor_days)
    if linked.expiry_date >= floor:
        return False
    await JobService(db, clock=lambda: now).patch(
        actor=SYSTEM,
        scope=JobScope(today=now.date()),
        job_id=linked.id,
        body=JobPatchIn(expiry_date=floor),
        commit=False,
    )
    return True


async def expire(
    db: AsyncSession, job: ExternalJob, counts: PresenceCounts, *, run_id: uuid.UUID, now: datetime
) -> None:
    if await set_presence(db, job, Presence.EXPIRED, run_id=run_id, now=now):
        counts.expired += 1
        counts.expired_job_ids.append(job.id)
    if await close_linked_job(db, job, now=now):
        counts.linked_jobs_closed += 1


async def apply_successful_read(
    db: AsyncSession,
    *,
    source_id: uuid.UUID,
    seen_job_ids: Collection[uuid.UUID],
    run_id: uuid.UUID,
    now: datetime,
    missing_threshold: int,
    open_ended_expiry_days: int,
) -> PresenceCounts:
    """Apply one successful, non-suspicious read of a Source. Runs in the Source's
    transaction."""
    counts = PresenceCounts()
    seen = set(seen_job_ids)
    jobs = (
        await db.scalars(
            select(ExternalJob)
            .where(ExternalJob.external_source_id == source_id)
            .order_by(ExternalJob.id)
            .with_for_update(of=ExternalJob)
            .execution_options(populate_existing=True)
        )
    ).all()
    today = now.date()
    for job in jobs:
        closing = stated_closing_date(await current_version(db, job.id))
        closing_passed = closing is not None and closing < today
        if job.id in seen:
            job.missing_streak = 0
            if closing_passed:
                # Still listed after its stated closing date: Expired, never re-listed.
                await expire(db, job, counts, run_id=run_id, now=now)
                continue
            if await set_presence(db, job, Presence.LISTED, run_id=run_id, now=now):
                counts.relisted += 1
        elif job.presence is not Presence.EXPIRED:
            job.missing_streak += 1
            if job.missing_streak >= missing_threshold:
                await expire(db, job, counts, run_id=run_id, now=now)
                continue
            if await set_presence(db, job, Presence.MISSING, run_id=run_id, now=now):
                counts.missing += 1
        if job.presence is Presence.EXPIRED:
            continue
        if closing_passed:
            await expire(db, job, counts, run_id=run_id, now=now)
            continue
        if await keep_expiry_floor(db, job, now=now, floor_days=open_ended_expiry_days):
            counts.linked_jobs_extended += 1
    await db.flush()
    return counts
