"""JobDashboardService: the job parts of the Admin_Workspace
(admin-dashboard-and-analytics 2.3-2.6, 2.9, 5, 6.5, 7).

Read-only: nothing here changes a job or writes a status-history entry (2.9).
Every method re-checks the HL_Admin role, independently of the router (7.1).
Counts come only from the Job_Application_Count_Source; when it fails, the
Jobs view still lists every job without counts and only the no-interest rule
refuses (7.6).
"""

import logging
import uuid
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.identity import IdentityClient, IdentityUnavailableError
from app.clients.job_application_counts import (
    JobApplicationCounts,
    JobApplicationCountSource,
    JobApplicationCountUnavailableError,
)
from app.core.clock import Clock, utc_today
from app.models.enums import JobSource, JobStatus
from app.models.job import Job
from app.schemas.dashboard import (
    JobAttentionItem,
    JobAttentionRule,
    JobsOverview,
    JobsOverviewRow,
    JobsSort,
    ReferralJobRank,
)
from app.services.errors import CountsUnavailable, Forbidden, TooManyJobs
from app.services.job_rules import is_open
from app.services.session import ReferrerStanding, Role, Session

logger = logging.getLogger(__name__)

SECONDS_PER_DAY = 86_400
# The Jobs view returns every job at once; above this a later spec adds paging.
MAX_OVERVIEW_JOBS = 2_000


def _require_admin(session: Session) -> None:
    """The service-layer role check, independent of the router dependency (7.1)."""
    if session.role is not Role.HL_ADMIN:
        raise Forbidden()


def whole_days(since: datetime, now: datetime) -> int:
    return max(0, int((now - since).total_seconds() // SECONDS_PER_DAY))


def no_interest_days(
    job: Job, counts: JobApplicationCounts, now: datetime, threshold_days: int
) -> int | None:
    """Age in days of an Open job nobody showed interest in, once at the threshold (2.3)."""
    if job.status is not JobStatus.OPEN or counts.interested != 0:
        return None
    age = whole_days(job.created_at, now)
    return age if age >= threshold_days else None


def expiring_days_left(job: Job, today: date, window_days: int) -> int | None:
    """Days left for an Open job whose expiry falls within the window (2.4)."""
    if job.status is not JobStatus.OPEN:
        return None
    left = (job.expiry_date - today).days
    return left if 0 <= left <= window_days else None


def sort_rows(rows: list[JobsOverviewRow], sort: JobsSort) -> list[JobsOverviewRow]:
    """Expiry soonest first; a count most first; ties by expiry, then title (5.4)."""
    by_expiry = sorted(rows, key=lambda r: (r.expiry_date, r.title.casefold(), str(r.job_id)))
    if sort is JobsSort.INTERESTED:
        return sorted(by_expiry, key=lambda r: -(r.interested or 0))
    if sort is JobsSort.SUBMITTED:
        return sorted(by_expiry, key=lambda r: -(r.submitted or 0))
    return by_expiry


class JobDashboardService:
    def __init__(
        self,
        db: AsyncSession,
        *,
        clock: Clock,
        tz: ZoneInfo,
        no_interest_days: int,
        expiring_days: int,
        counts: JobApplicationCountSource,
        identity: IdentityClient,
    ) -> None:
        self._db = db
        self._clock = clock
        self._tz = tz
        self._no_interest_days = no_interest_days
        self._expiring_days = expiring_days
        self._counts = counts
        self._identity = identity

    async def _counts_for(
        self, jobs: Sequence[Job]
    ) -> Mapping[uuid.UUID, JobApplicationCounts] | None:
        await self._db.commit()  # no transaction is held across the peer call
        if not jobs:
            return {}
        try:
            return await self._counts.get_counts([job.id for job in jobs])
        except JobApplicationCountUnavailableError:
            logger.info("job application counts unavailable for the admin dashboard")
            return None

    async def _standings(self, jobs: Sequence[Job]) -> dict[uuid.UUID, ReferrerStanding]:
        posters = list(dict.fromkeys(j.posted_by for j in jobs if j.source is JobSource.REFERRAL))
        if not posters:
            return {}
        try:
            return dict(await self._identity.get_standings(posters))
        except IdentityUnavailableError:
            logger.info("referrer names unavailable for the admin dashboard")
            return {}

    async def attention_jobs(
        self, *, session: Session, rule: JobAttentionRule | None = None
    ) -> list[JobAttentionItem]:
        """Open jobs without interest after the threshold and Open jobs expiring
        within the window; a job matching both appears once per rule (2.3-2.6).

        Asked for both rules or for ``job_no_interest`` alone, an unavailable count
        source is 503 ``counts_unavailable``; ``job_expiring`` needs no count (7.6).
        """
        _require_admin(session)
        now = self._clock()
        today = now.astimezone(self._tz).date()
        jobs = list((await self._db.scalars(select(Job).where(Job.status == JobStatus.OPEN))).all())
        items: list[JobAttentionItem] = []
        if rule in (None, "job_no_interest"):
            old = [j for j in jobs if whole_days(j.created_at, now) >= self._no_interest_days]
            counts = await self._counts_for(old)
            if counts is None:
                raise CountsUnavailable()
            for job in old:
                found = counts.get(job.id)
                days = (
                    no_interest_days(job, found, now, self._no_interest_days)
                    if found is not None
                    else None
                )
                if days is not None:
                    items.append(self._item(job, "job_no_interest", days))
        if rule in (None, "job_expiring"):
            for job in jobs:
                left = expiring_days_left(job, today, self._expiring_days)
                if left is not None:
                    items.append(self._item(job, "job_expiring", left))
        return items

    @staticmethod
    def _item(job: Job, rule: JobAttentionRule, days: int) -> JobAttentionItem:
        return JobAttentionItem(
            job_id=job.id, title=job.title, company_name=job.company_name, rule=rule, days=days
        )

    async def jobs_overview(
        self,
        *,
        session: Session,
        source: JobSource | None = None,
        status: JobStatus | None = None,
        sort: JobsSort = JobsSort.EXPIRY,
    ) -> JobsOverview:
        """Every job with its source, status, expired mark, Referrer name, expiry and
        the two counts; counts are null when unavailable (5.1-5.4, 5.6, 7.6)."""
        _require_admin(session)
        query = select(Job)
        if source is not None:
            query = query.where(Job.source == source)
        if status is not None:
            query = query.where(Job.status == status)
        total = await self._db.scalar(select(func.count()).select_from(query.subquery()))
        if (total or 0) > MAX_OVERVIEW_JOBS:
            raise TooManyJobs()
        jobs = list((await self._db.scalars(query)).all())
        today = utc_today(self._clock)
        counts = await self._counts_for(jobs)
        standings = await self._standings(jobs)
        rows: list[JobsOverviewRow] = []
        for job in jobs:
            found = counts.get(job.id) if counts is not None else None
            standing = standings.get(job.posted_by) if job.source is JobSource.REFERRAL else None
            rows.append(
                JobsOverviewRow(
                    job_id=job.id,
                    title=job.title,
                    company_name=job.company_name,
                    source=job.source,
                    status=job.status,
                    expired=job.status is JobStatus.OPEN
                    and not is_open(job.status, job.expiry_date, today),
                    posted_by_name=standing.full_name if standing is not None else None,
                    expiry_date=job.expiry_date,
                    interested=found.interested if found is not None else None,
                    submitted=found.submitted if found is not None else None,
                )
            )
        available = counts is not None
        return JobsOverview(
            rows=sort_rows(rows, sort if available else JobsSort.EXPIRY),
            counts_available=available,
        )

    async def referral_ranking(self, *, session: Session) -> list[ReferralJobRank]:
        """Referral jobs by submitted applications, most first (6.5).

        503 ``counts_unavailable`` when the counts cannot be read.
        """
        _require_admin(session)
        jobs = list(
            (await self._db.scalars(select(Job).where(Job.source == JobSource.REFERRAL))).all()
        )
        counts = await self._counts_for(jobs)
        if counts is None:
            raise CountsUnavailable()
        ranks = [
            ReferralJobRank(
                job_id=job.id,
                title=job.title,
                company_name=job.company_name,
                submitted=counts[job.id].submitted if job.id in counts else 0,
            )
            for job in jobs
        ]
        return sorted(ranks, key=lambda r: (-r.submitted, r.title.casefold(), str(r.job_id)))
