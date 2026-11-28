"""ApplicationDashboardService: the admin dashboard reads owned by this service
(admin-dashboard-and-analytics 2.1, 2.5, 2.7, 6.2, 7.1-7.4).

Read-only: nothing here changes an Application or writes a timeline entry
(2.9). Every method re-checks the HL_Admin role, independently of the router
dependency (7.1, NFR 2.1). Job titles and candidate names come from the same
batched lookups the admin application list uses; either is None when its
owning service is unavailable, and the list itself still answers (7.6).
"""

import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.candidate import CandidateClient, CandidateSummary, CandidateUnavailableError
from app.clients.job import JobClient, JobSnapshot, JobUnavailableError
from app.core.clock import Clock
from app.models.application import Application
from app.models.application_timeline import ApplicationTimelineEntry
from app.models.enums import ActorKind, ApplicationStatus
from app.schemas.dashboard import (
    ApplicationAttentionItem,
    ApplicationStatusCounts,
    JobApplicationCounts,
)
from app.services.dashboard_rules import SECONDS_PER_DAY, STALLED_STATUSES, stalled_days
from app.services.errors import Forbidden
from app.services.session import Role, Session
from app.services.transitions import ACTIVE, TERMINAL


class ApplicationDashboardService:
    def __init__(
        self,
        db: AsyncSession,
        jobs: JobClient,
        candidates: CandidateClient,
        clock: Clock,
        attention_days: int,
    ) -> None:
        self._db = db
        self._jobs = jobs
        self._candidates = candidates
        self._clock = clock
        self._attention_days = attention_days

    async def attention_applications(self, *, session: Session) -> list[ApplicationAttentionItem]:
        """Applications in Submitted, Interviewing or Offer unchanged for the threshold,
        longest-waiting first (2.1, 2.5). Stale and terminal statuses never match (2.7)."""
        _require_admin(session)
        now = self._clock()
        cutoff = now - timedelta(seconds=self._attention_days * SECONDS_PER_DAY)
        result = await self._db.scalars(
            select(Application)
            .where(
                Application.status.in_(STALLED_STATUSES),
                Application.status_changed_at <= cutoff,
            )
            .order_by(Application.status_changed_at, Application.id)
        )
        rows = list(result.all())
        await self._db.commit()  # no transaction is held across the peer calls
        jobs = await self._jobs_for(rows)
        candidates = await self._candidates_for(rows)
        items: list[ApplicationAttentionItem] = []
        for app in rows:
            days = stalled_days(app.status, app.status_changed_at, now, self._attention_days)
            if days is None:  # the SQL filter and the pure rule always agree; belt and braces
                continue
            job = None if jobs is None else jobs.get(app.job_id)
            candidate = None if candidates is None else candidates.get(app.candidate_account_id)
            items.append(
                ApplicationAttentionItem(
                    application_id=app.id,
                    job_id=app.job_id,
                    candidate_account_id=app.candidate_account_id,
                    job_title=job.title if job is not None else None,
                    candidate_name=candidate.full_name if candidate is not None else None,
                    status=app.status,
                    days=days,
                )
            )
        return items

    async def status_counts(self, *, session: Session) -> ApplicationStatusCounts:
        """Applications per status in one GROUP BY, Stale apart (6.2)."""
        _require_admin(session)
        result = await self._db.execute(
            select(Application.status, func.count()).group_by(Application.status)
        )
        found: dict[ApplicationStatus, int] = {
            ApplicationStatus(status): int(count) for status, count in result.all()
        }
        return ApplicationStatusCounts(
            active={s: found.get(s, 0) for s in ApplicationStatus if s in ACTIVE},
            closed={s: found.get(s, 0) for s in ApplicationStatus if s in TERMINAL},
            stale=found.get(ApplicationStatus.STALE, 0),
        )

    # --- Internal contracts (no session: the key check runs in the router) -------

    async def job_counts(
        self, job_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, JobApplicationCounts]:
        """Per job: applications not Stale, and of those the submitted ones (2.3, 5.2, 5.3).

        Every requested id gets an entry, zeros when the job has no application.
        """
        unique = list(dict.fromkeys(job_ids))
        found: dict[uuid.UUID, JobApplicationCounts] = {
            job_id: JobApplicationCounts(interested=0, submitted=0) for job_id in unique
        }
        if not unique:
            return found
        submitted = func.count().filter(Application.submission_marker_at.is_not(None))
        rows = await self._db.execute(
            select(Application.job_id, func.count(), submitted)
            .where(
                Application.job_id.in_(unique),
                Application.status != ApplicationStatus.STALE,
            )
            .group_by(Application.job_id)
        )
        for job_id, interested, submitted_count in rows.all():
            found[job_id] = JobApplicationCounts(
                interested=int(interested), submitted=int(submitted_count)
            )
        return found

    async def candidate_activity(
        self, account_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, datetime]:
        """Per account: the newest status change the Candidate made themselves (2.2).

        HL overrides and system changes are not activity; accounts without any
        Candidate change are omitted.
        """
        unique = list(dict.fromkeys(account_ids))
        if not unique:
            return {}
        rows = await self._db.execute(
            select(Application.candidate_account_id, func.max(ApplicationTimelineEntry.created_at))
            .join(Application, Application.id == ApplicationTimelineEntry.application_id)
            .where(
                Application.candidate_account_id.in_(unique),
                ApplicationTimelineEntry.actor_kind == ActorKind.CANDIDATE,
            )
            .group_by(Application.candidate_account_id)
        )
        return {account_id: newest for account_id, newest in rows.all()}

    async def _jobs_for(self, rows: Sequence[Application]) -> dict[uuid.UUID, JobSnapshot] | None:
        if not rows:
            return {}
        try:
            return await self._jobs.get_jobs([app.job_id for app in rows])
        except JobUnavailableError:
            return None

    async def _candidates_for(
        self, rows: Sequence[Application]
    ) -> dict[uuid.UUID, CandidateSummary] | None:
        if not rows:
            return {}
        try:
            return await self._candidates.lookup_candidates(
                [app.candidate_account_id for app in rows]
            )
        except CandidateUnavailableError:
            return None


def _require_admin(session: Session) -> None:
    """The service-layer role check, independent of the router dependency (7.1)."""
    if session.role is not Role.HL_ADMIN:
        raise Forbidden()
