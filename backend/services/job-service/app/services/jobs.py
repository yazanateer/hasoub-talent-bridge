"""Job writes shared by every audience (referrers-and-jobs Requirements 7, 8, 10).

Callers resolve the actor and the row-level ``JobScope`` first (ReferrerJobService,
AdminJobService); this layer never trusts a client-supplied source, owner or
status. Every status change and the creation append one Job_Status_History row in
the same transaction; every applied edit appends one job_edit_audit row naming
the changed fields, never their values.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock, utc_today, utcnow
from app.models.enums import JobReason, JobSource, JobStatus, SkillKind
from app.models.job import Job
from app.models.job_edit_audit import JobEditAudit
from app.models.job_skill import JobSkill
from app.models.job_status_history import JobStatusHistory
from app.schemas.common import SalaryRange
from app.schemas.job_input import JobCreateIn, JobPatchIn
from app.services.errors import JobClosed, NotFound, ValidationFailed
from app.services.job_rules import (
    FieldError,
    JobFields,
    JobScope,
    changed_fields,
    merge_patch,
    normalize_job_input,
    skill_key,
    validate_job_fields,
)
from app.services.job_transitions import ActorKind, decide


@dataclass(frozen=True)
class Actor:
    """The already-authorized actor of a write."""

    account_id: uuid.UUID
    kind: ActorKind


def job_fields(job: Job) -> JobFields:
    """The stored editable fields of ``job``, in the shape the rules work on."""
    salary = None
    if job.salary_min is not None and job.salary_max is not None and job.salary_currency:
        salary = SalaryRange(
            minimum=job.salary_min, maximum=job.salary_max, currency=job.salary_currency
        )
    return JobFields(
        title=job.title,
        company_name=job.company_name,
        location=job.location,
        is_remote=job.is_remote,
        employment_type=job.employment_type,
        seniority=job.seniority,
        description=job.description,
        required_skills=skills_of(job, SkillKind.REQUIRED),
        nice_to_have_skills=skills_of(job, SkillKind.NICE_TO_HAVE),
        salary=salary,
        application_link=job.application_link,
        expiry_date=job.expiry_date,
    )


def skills_of(job: Job, kind: SkillKind) -> tuple[str, ...]:
    return tuple(s.name for s in sorted(job.skills, key=lambda s: s.position) if s.kind is kind)


def _skill_rows(fields: JobFields) -> list[JobSkill]:
    rows: list[JobSkill] = []
    for kind, names in (
        (SkillKind.REQUIRED, fields.required_skills),
        (SkillKind.NICE_TO_HAVE, fields.nice_to_have_skills),
    ):
        rows.extend(
            JobSkill(kind=kind, position=position, name=name, name_key=skill_key(name))
            for position, name in enumerate(names)
        )
    return rows


def _raise_if_invalid(errors: Sequence[FieldError]) -> None:
    if errors:
        raise ValidationFailed([e.field for e in errors], errors[0].message)


def _apply_scalars(job: Job, fields: JobFields) -> None:
    job.title = fields.title
    job.company_name = fields.company_name
    job.location = fields.location
    job.is_remote = fields.is_remote
    job.employment_type = fields.employment_type
    job.seniority = fields.seniority
    job.description = fields.description
    job.salary_min = fields.salary.minimum if fields.salary else None
    job.salary_max = fields.salary.maximum if fields.salary else None
    job.salary_currency = fields.salary.currency if fields.salary else None
    job.application_link = fields.application_link
    job.expiry_date = fields.expiry_date


class JobService:
    def __init__(self, db: AsyncSession, clock: Clock = utcnow) -> None:
        self._db = db
        self._clock = clock

    async def _finish(self, commit: bool) -> None:
        if commit:
            await self._db.commit()
        else:
            await self._db.flush()

    async def _abort(self, commit: bool) -> None:
        # Inside a caller's transaction (``commit=False``) the caller decides what to
        # roll back; on its own, a failed write releases its row lock here.
        if commit:
            await self._db.rollback()

    async def create(
        self, *, actor: Actor, source: JobSource, body: JobCreateIn, commit: bool = True
    ) -> Job:
        """Create an Open job with revision 1 and its Created history row, atomically.

        ``source`` and ``posted_by`` come from the caller's session only (7.10).
        ``commit=False`` flushes into the caller's transaction instead of committing
        (external-job-feed approval and Linked_Job upkeep, 16.7, 14.5, 14.6).
        """
        now = self._clock()
        fields = normalize_job_input(body)
        _raise_if_invalid(
            validate_job_fields(fields, today=utc_today(self._clock), previous_expiry=None)
        )
        job = Job(
            id=uuid.uuid4(),
            source=source,
            posted_by=actor.account_id,
            status=JobStatus.OPEN,
            revision=1,
            created_at=now,
            updated_at=now,
            skills=_skill_rows(fields),
        )
        _apply_scalars(job, fields)
        self._db.add(job)
        self._db.add(
            JobStatusHistory(
                job_id=job.id,
                from_status=None,
                to_status=JobStatus.OPEN,
                actor_id=actor.account_id,
                reason=JobReason.CREATED,
                created_at=now,
            )
        )
        await self._finish(commit)
        return job

    async def patch(
        self,
        *,
        actor: Actor,
        scope: JobScope,
        job_id: uuid.UUID,
        body: JobPatchIn,
        commit: bool = True,
    ) -> Job:
        """Apply an edit to an Open or Paused job in ``scope``.

        A patch that changes nothing writes nothing (design D8). ``source`` and
        ``posted_by`` are never touched.
        """
        job = await self._load_for_update(scope, job_id)
        if job.status is JobStatus.CLOSED:
            await self._abort(commit)
            raise JobClosed(JobStatus.CLOSED.value)
        before = job_fields(job)
        after = merge_patch(before, body)
        errors = validate_job_fields(
            after, today=utc_today(self._clock), previous_expiry=before.expiry_date
        )
        if errors:
            await self._abort(commit)
            _raise_if_invalid(errors)
        changed = changed_fields(before, after)
        if not changed:
            # Nothing is pending, so this writes nothing; it only ends the transaction
            # and releases the row lock without expiring ``job`` (as a rollback would).
            if commit:
                await self._db.commit()
            return job
        _apply_scalars(job, after)
        if {"required_skills", "nice_to_have_skills"} & set(changed):
            # Delete the old rows before inserting the new ones, so a skill moving
            # between lists never trips the (job_id, name_key) unique constraint.
            job.skills.clear()
            await self._db.flush()
            job.skills.extend(_skill_rows(after))
        now = self._clock()
        job.revision += 1
        job.updated_at = now
        self._db.add(
            JobEditAudit(
                job_id=job.id,
                actor_id=actor.account_id,
                changed_fields=changed,
                revision_after=job.revision,
                created_at=now,
            )
        )
        await self._finish(commit)
        return job

    async def change_status(
        self,
        *,
        actor: Actor,
        scope: JobScope,
        job_id: uuid.UUID,
        target: JobStatus,
        commit: bool = True,
    ) -> Job:
        """Apply one Job_Transition_Table edge with its history row, atomically.

        The row lock serializes concurrent changes; the loser re-reads the committed
        status and is rejected by the table (8.9).
        """
        job = await self._load_for_update(scope, job_id)
        try:
            rule = decide(job.status, target, actor.kind)
        except Exception:
            await self._abort(commit)
            raise
        now = self._clock()
        previous = job.status
        job.status = target
        if target is JobStatus.CLOSED:
            job.closed_reason = rule.reason
            job.closed_at = now
        job.revision += 1
        job.updated_at = now
        self._db.add(
            JobStatusHistory(
                job_id=job.id,
                from_status=previous,
                to_status=target,
                actor_id=actor.account_id,
                reason=rule.reason,
                created_at=now,
            )
        )
        await self._finish(commit)
        return job

    async def history(self, *, scope: JobScope, job_id: uuid.UUID) -> list[JobStatusHistory]:
        """All entries of a job in ``scope``: ascending time, ties by append order (8.12)."""
        exists = await self._db.scalar(select(Job.id).where(Job.id == job_id, scope.to_sql()))
        if exists is None:
            raise NotFound()
        rows = await self._db.scalars(
            select(JobStatusHistory)
            .where(JobStatusHistory.job_id == job_id)
            .order_by(JobStatusHistory.created_at.asc(), JobStatusHistory.id.asc())
        )
        return list(rows.all())

    async def _load_for_update(self, scope: JobScope, job_id: uuid.UUID) -> Job:
        job = await self._db.scalar(
            select(Job)
            .where(Job.id == job_id, scope.to_sql())
            .with_for_update(of=Job)
            .execution_options(populate_existing=True)
        )
        if job is None:
            raise NotFound()
        return job
