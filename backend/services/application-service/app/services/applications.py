"""ApplicationService: Apply, Self_Report, Override and the read views.

Every status change goes through ``apply_transition`` with the Application row
locked (``SELECT ... FOR UPDATE``), so concurrent changes serialize and exactly
one timeline entry is written per applied change, in the same transaction
(applications-external-flow 3.7, 3.8, 6.3). Peer calls never run inside a
database transaction. Every method re-checks the caller's role and applies its
own row filter, independently of the router dependency (12.1).
"""

import base64
import binascii
import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import ColumnElement, Select, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.candidate import (
    APPROVED_ACTIVE,
    CandidateClient,
    CandidateSummary,
    CandidateUnavailableError,
    LifecycleState,
    Unavailable,
)
from app.clients.job import JobClient, JobSnapshot, JobUnavailableError
from app.core.clock import Clock
from app.models.application import Application
from app.models.application_timeline import ApplicationTimelineEntry
from app.models.enums import MAX_PAGE_SIZE, ActorKind, ApplicationStatus, PlacementStatus
from app.schemas.admin import (
    AdminApplicationPage,
    ApplicationAdminDetail,
    ApplicationAdminListItem,
    CandidateSummaryRead,
    TimelineAdminRead,
)
from app.schemas.candidate import ApplicationCandidateRead, ApplyResult, TimelineCandidateRead
from app.schemas.common import JobSummary, Page
from app.services.errors import (
    ApplyNotAvailable,
    DependencyUnavailable,
    Forbidden,
    JobNotOpen,
    NotFound,
    TransitionNotPermitted,
    ValidationFailed,
)
from app.services.session import Actor, Role, Session
from app.services.transitions import ACTIVE, SUBMISSION_STATUSES, allowed_targets, decide
from app.worker.queue import Enqueue, WorkItem, WorkKind

logger = logging.getLogger(__name__)

_UNIQUE_PAIR = "uq_application_candidate_job"


@dataclass(frozen=True)
class AdminFilters:
    status: ApplicationStatus | None = None
    job_id: uuid.UUID | None = None
    candidate_account_id: uuid.UUID | None = None
    needs_attention: bool | None = None


def apply_transition(
    db: AsyncSession,
    app: Application,
    target: ApplicationStatus,
    actor: Actor,
    *,
    now: datetime,
    is_override: bool = False,
) -> bool:
    """Apply one status change to a locked row. Returns False for a same-status no-op.

    The caller holds the row lock and commits. Raises TransitionNotPermitted,
    having changed nothing, when the rules do not allow the change.
    """
    current = app.status
    if target is current:
        return False  # idempotent no-op: nothing written (4.4, 5.4)
    if not decide(actor.kind, current, target):
        raise TransitionNotPermitted(current.value)
    app.status = target
    app.status_changed_at = now
    if target in SUBMISSION_STATUSES and app.submission_marker_at is None:
        app.submission_marker_at = now  # set once, never cleared (3.9, 9.11)
    if target is ApplicationStatus.SUBMITTED:
        # A new Nudge_Cycle: every threshold applies again (8.5, 9.7).
        app.nudge_cycle += 1
        app.cycle_started_at = now
        app.nudge_email_sent_at = None
        app.nudge_email_attempts = 0
        app.needs_attention_since = None
    else:
        # Leaving Submitted ends the cycle and clears the flag (8.3, 9.8).
        app.cycle_started_at = None
        app.needs_attention_since = None
    if target is ApplicationStatus.HIRED and app.placement_status is None:
        app.placement_status = PlacementStatus.PENDING  # Placement_Request due (10.1)
    db.add(
        ApplicationTimelineEntry(
            application_id=app.id,
            from_status=current,
            to_status=target,
            actor_id=actor.id,
            actor_kind=actor.kind,
            is_override=is_override,
            created_at=now,
        )
    )
    return True


def encode_cursor(changed_at: datetime, application_id: uuid.UUID) -> str:
    """Opaque keyset cursor over ``(status_changed_at DESC, id DESC)``."""
    raw = f"{changed_at.astimezone(UTC).isoformat()}|{application_id}".encode()
    return base64.urlsafe_b64encode(raw).decode("ascii")


def decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode()
        stamp, application_id = raw.split("|", 1)
        changed_at = datetime.fromisoformat(stamp)
        if changed_at.tzinfo is None:
            raise ValueError("naive timestamp")
        return changed_at, uuid.UUID(application_id)
    except (binascii.Error, UnicodeError, ValueError) as exc:
        raise ValidationFailed(["cursor"], "The cursor is not valid.") from exc


def _job_summary(job: JobSnapshot | None) -> JobSummary | None:
    if job is None:
        return None
    return JobSummary(
        title=job.title,
        company_name=job.company_name,
        is_open=job.is_open,
        application_link=job.application_link,
    )


def _candidate_read(app: Application, job: JobSnapshot | None) -> ApplicationCandidateRead:
    targets = allowed_targets(ActorKind.CANDIDATE, app.status)
    return ApplicationCandidateRead(
        id=app.id,
        job_id=app.job_id,
        status=app.status,
        created_at=app.created_at,
        status_changed_at=app.status_changed_at,
        allowed_statuses=[status for status in ApplicationStatus if status in targets],
        job=_job_summary(job),
        job_details_available=job is not None,
    )


def _admin_item(
    app: Application, job: JobSnapshot | None, candidate: CandidateSummary | None
) -> ApplicationAdminListItem:
    return ApplicationAdminListItem(
        id=app.id,
        job_id=app.job_id,
        candidate_account_id=app.candidate_account_id,
        status=app.status,
        needs_attention=app.needs_attention,
        created_at=app.created_at,
        status_changed_at=app.status_changed_at,
        submission_marker_at=app.submission_marker_at,
        job=_job_summary(job),
        job_details_available=job is not None,
        candidate=(
            CandidateSummaryRead(
                record_id=candidate.record_id,
                full_name=candidate.full_name,
                lifecycle_state=candidate.lifecycle_state,
            )
            if candidate is not None
            else None
        ),
        candidate_details_available=candidate is not None,
    )


class ApplicationService:
    def __init__(
        self,
        db: AsyncSession,
        jobs: JobClient,
        candidates: CandidateClient,
        clock: Clock,
        enqueue: Enqueue,
    ) -> None:
        self._db = db
        self._jobs = jobs
        self._candidates = candidates
        self._clock = clock
        self._enqueue = enqueue

    # --- Apply ------------------------------------------------------------------

    async def apply(self, session: Session, credentials: str, job_id: uuid.UUID) -> ApplyResult:
        """Record ``Interested`` for the caller on an open job and return the link.

        Job state and link come from the Job_Read_Contract on every call, never
        from the client (1.9). No score is consulted (1.10). Fails closed when a
        peer is unavailable (13.6, 13.7).
        """
        _require(session, Role.CANDIDATE)
        existing = await self._find_pair(session.account_id, job_id)
        await self._db.commit()  # no transaction is held across the peer calls
        try:
            job = await self._jobs.get_job(job_id)
        except JobUnavailableError as exc:
            raise DependencyUnavailable() from exc
        if job is None:
            raise NotFound()
        if existing is not None:
            # The pair's one application, in whatever status it holds (1.4, 2.4).
            return _apply_result(existing, job, created=False)

        lifecycle = await self._candidates.get_own_lifecycle(credentials)
        if isinstance(lifecycle, Unavailable):
            raise DependencyUnavailable()
        if not isinstance(lifecycle, LifecycleState) or lifecycle.value != APPROVED_ACTIVE:
            raise ApplyNotAvailable()
        if not job.is_open:
            raise JobNotOpen()

        now = self._clock()
        app = Application(
            id=uuid.uuid4(),
            candidate_account_id=session.account_id,
            job_id=job_id,
            status=ApplicationStatus.INTERESTED,
            created_at=now,
            status_changed_at=now,
            nudge_cycle=0,
            nudge_email_attempts=0,
            placement_attempts=0,
        )
        actor = Actor.candidate(session)
        self._db.add(app)
        try:
            await self._db.flush()
            self._db.add(
                ApplicationTimelineEntry(
                    application_id=app.id,
                    from_status=None,
                    to_status=ApplicationStatus.INTERESTED,
                    actor_id=actor.id,
                    actor_kind=actor.kind,
                    is_override=False,
                    created_at=now,
                )
            )
            await self._db.commit()
        except IntegrityError as exc:
            await self._db.rollback()
            if _UNIQUE_PAIR not in str(exc.orig):
                raise
            # A concurrent Apply won: every request gets that one row (2.2).
            winner = await self._find_pair(session.account_id, job_id)
            await self._db.commit()
            if winner is None:
                raise
            return _apply_result(winner, job, created=False)
        return _apply_result(app, job, created=True)

    async def _find_pair(self, account_id: uuid.UUID, job_id: uuid.UUID) -> Application | None:
        return await self._db.scalar(
            select(Application)
            .where(Application.candidate_account_id == account_id, Application.job_id == job_id)
            .execution_options(populate_existing=True)
        )

    # --- Status changes ---------------------------------------------------------

    async def self_report(
        self, session: Session, application_id: uuid.UUID, target: ApplicationStatus
    ) -> ApplicationCandidateRead:
        """A Candidate-initiated change on the Candidate's own Application.

        Another Candidate's application is NotFound (4.3). The Job is not
        consulted to decide the change, so a paused or closed job never blocks
        it (4.9, A6).
        """
        _require(session, Role.CANDIDATE)
        _reject_stale(target)
        app = await self._locked(
            Application.id == application_id,
            Application.candidate_account_id == session.account_id,
        )
        await self._change(app, target, Actor.candidate(session), is_override=False)
        jobs = await self._jobs_for([app])
        return _candidate_read(app, _lookup(jobs, app.job_id))

    async def override(
        self, session: Session, application_id: uuid.UUID, target: ApplicationStatus
    ) -> ApplicationAdminDetail:
        """An HL_Admin sets any status other than ``Stale`` and the current one (5.1-5.5).

        Leaving ``Hired`` never calls candidate-service: an applied ``Placed``
        lifecycle state is not reversed (5.8).
        """
        _require(session, Role.HL_ADMIN)
        _reject_stale(target)
        app = await self._locked(Application.id == application_id)
        await self._change(app, target, Actor.admin(session), is_override=True)
        return await self._admin_detail(app)

    async def _locked(self, *criteria: ColumnElement[bool]) -> Application:
        app = await self._db.scalar(
            select(Application)
            .where(*criteria)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if app is None:
            await self._db.rollback()
            raise NotFound()
        return app

    async def _change(
        self, app: Application, target: ApplicationStatus, actor: Actor, *, is_override: bool
    ) -> None:
        """Transition the locked row and commit; then hand placement to the worker."""
        try:
            changed = apply_transition(
                self._db, app, target, actor, now=self._clock(), is_override=is_override
            )
        except TransitionNotPermitted:
            await self._db.rollback()  # release the row lock; nothing changed (3.6)
            raise
        await self._db.commit()
        if changed and target is ApplicationStatus.HIRED:
            await self._enqueue_placement(app)

    async def _enqueue_placement(self, app: Application) -> None:
        """Best effort: the sweep re-enqueues any placement still Pending (10.5)."""
        if app.placement_status is not PlacementStatus.PENDING:
            return
        try:
            await self._enqueue(WorkItem(WorkKind.PLACEMENT, app.id))
        except Exception:
            logger.exception("could not enqueue the placement for application %s", app.id)

    # --- Candidate reads --------------------------------------------------------

    async def list_own(
        self, session: Session, cursor: str | None, limit: int
    ) -> Page[ApplicationCandidateRead]:
        """The caller's own applications in every status, newest change first (7.1, 12.5)."""
        _require(session, Role.CANDIDATE)
        query = select(Application).where(Application.candidate_account_id == session.account_id)
        rows, next_cursor = await self._page(query, cursor, limit)
        jobs = await self._jobs_for(rows)
        return Page[ApplicationCandidateRead](
            items=[_candidate_read(app, _lookup(jobs, app.job_id)) for app in rows],
            next_cursor=next_cursor,
        )

    async def get_own(
        self, session: Session, application_id: uuid.UUID
    ) -> ApplicationCandidateRead:
        _require(session, Role.CANDIDATE)
        app = await self._own(session, Application.id == application_id)
        jobs = await self._jobs_for([app])
        return _candidate_read(app, _lookup(jobs, app.job_id))

    async def get_own_for_job(
        self, session: Session, job_id: uuid.UUID
    ) -> ApplicationCandidateRead:
        """NotFound when the caller has no application for the job (7.2)."""
        _require(session, Role.CANDIDATE)
        app = await self._own(session, Application.job_id == job_id)
        jobs = await self._jobs_for([app])
        return _candidate_read(app, _lookup(jobs, app.job_id))

    async def own_history(
        self, session: Session, application_id: uuid.UUID
    ) -> list[TimelineCandidateRead]:
        """Status, actor kind and time only: no actor id, no Override indicator (6.5)."""
        _require(session, Role.CANDIDATE)
        app = await self._own(session, Application.id == application_id)
        entries = await self._timeline(app.id)
        await self._db.commit()
        return [
            TimelineCandidateRead(
                from_status=entry.from_status,
                to_status=entry.to_status,
                actor_kind=entry.actor_kind,
                created_at=entry.created_at,
            )
            for entry in entries
        ]

    async def _own(self, session: Session, criterion: ColumnElement[bool]) -> Application:
        app = await self._db.scalar(
            select(Application).where(
                criterion, Application.candidate_account_id == session.account_id
            )
        )
        if app is None:
            raise NotFound()
        return app

    # --- HL_Admin reads ---------------------------------------------------------

    async def list_admin(
        self, session: Session, filters: AdminFilters, cursor: str | None, limit: int
    ) -> AdminApplicationPage:
        """Every application matching the filters, ``Stale`` included (7.5, 7.8)."""
        _require(session, Role.HL_ADMIN)
        criteria = _filter_criteria(filters)
        rows, next_cursor = await self._page(select(Application).where(*criteria), cursor, limit)
        active_count = await self._db.scalar(
            select(func.count())
            .select_from(Application)
            .where(*criteria, Application.status.in_(ACTIVE))
        )
        jobs = await self._jobs_for(rows)
        candidates = await self._candidates_for(rows)
        return AdminApplicationPage(
            items=[
                _admin_item(
                    app, _lookup(jobs, app.job_id), _lookup(candidates, app.candidate_account_id)
                )
                for app in rows
            ],
            next_cursor=next_cursor,
            active_count=int(active_count or 0),
        )

    async def get_admin(
        self, session: Session, application_id: uuid.UUID
    ) -> ApplicationAdminDetail:
        _require(session, Role.HL_ADMIN)
        app = await self._db.scalar(select(Application).where(Application.id == application_id))
        if app is None:
            raise NotFound()
        return await self._admin_detail(app)

    async def _admin_detail(self, app: Application) -> ApplicationAdminDetail:
        entries = await self._timeline(app.id)
        jobs = await self._jobs_for([app])
        candidates = await self._candidates_for([app])
        item = _admin_item(
            app, _lookup(jobs, app.job_id), _lookup(candidates, app.candidate_account_id)
        )
        return ApplicationAdminDetail(
            **item.model_dump(),
            placement_status=app.placement_status,
            timeline=[
                TimelineAdminRead(
                    from_status=entry.from_status,
                    to_status=entry.to_status,
                    actor_id=entry.actor_id,
                    actor_kind=entry.actor_kind,
                    is_override=entry.is_override,
                    created_at=entry.created_at,
                )
                for entry in entries
            ],
        )

    # --- Shared helpers ---------------------------------------------------------

    async def _timeline(self, application_id: uuid.UUID) -> Sequence[ApplicationTimelineEntry]:
        """Ascending by timestamp, ties broken by append order (6.4)."""
        result = await self._db.scalars(
            select(ApplicationTimelineEntry)
            .where(ApplicationTimelineEntry.application_id == application_id)
            .order_by(ApplicationTimelineEntry.created_at, ApplicationTimelineEntry.id)
        )
        return result.all()

    async def _page(
        self, query: Select[Application], cursor: str | None, limit: int
    ) -> tuple[list[Application], str | None]:
        """One keyset page ordered by ``(status_changed_at DESC, id DESC)``."""
        limit = max(1, min(limit, MAX_PAGE_SIZE))
        if cursor is not None:
            before_at, before_id = decode_cursor(cursor)
            query = query.where(
                (Application.status_changed_at < before_at)
                | ((Application.status_changed_at == before_at) & (Application.id < before_id))
            )
        result = await self._db.scalars(
            query.order_by(Application.status_changed_at.desc(), Application.id.desc()).limit(
                limit + 1
            )
        )
        rows = list(result.all())
        next_cursor = None
        if len(rows) > limit:
            rows = rows[:limit]
            next_cursor = encode_cursor(rows[-1].status_changed_at, rows[-1].id)
        return rows, next_cursor

    async def _jobs_for(self, rows: Sequence[Application]) -> dict[uuid.UUID, JobSnapshot] | None:
        """One batched job request per page; None when the contract is unavailable (7.3, 7.4)."""
        await self._db.commit()  # no transaction is held across the peer call
        if not rows:
            return {}
        try:
            return await self._jobs.get_jobs([app.job_id for app in rows])
        except JobUnavailableError:
            return None

    async def _candidates_for(
        self, rows: Sequence[Application]
    ) -> dict[uuid.UUID, CandidateSummary] | None:
        """One batched candidate lookup per page; None when it is unavailable (7.11, 7.12)."""
        if not rows:
            return {}
        try:
            return await self._candidates.lookup_candidates(
                [app.candidate_account_id for app in rows]
            )
        except CandidateUnavailableError:
            return None


def _require(session: Session, role: Role) -> None:
    """The service-layer role check, independent of the router dependency (12.1)."""
    if session.role is not role:
        raise Forbidden()


def _reject_stale(target: ApplicationStatus) -> None:
    """``Stale`` is never a requestable status, whatever the caller (4.5, 5.5)."""
    if target is ApplicationStatus.STALE:
        raise ValidationFailed(["status"], "Stale cannot be requested.")


def _lookup[K, V](found: dict[K, V] | None, key: K) -> V | None:
    return None if found is None else found.get(key)


def _apply_result(app: Application, job: JobSnapshot, *, created: bool) -> ApplyResult:
    return ApplyResult(
        application=_candidate_read(app, job),
        application_link=job.application_link,
        job_is_open=job.is_open,
        created=created,
    )


def _filter_criteria(filters: AdminFilters) -> list[ColumnElement[bool]]:
    criteria: list[ColumnElement[bool]] = []
    if filters.status is not None:
        criteria.append(Application.status == filters.status)
    if filters.job_id is not None:
        criteria.append(Application.job_id == filters.job_id)
    if filters.candidate_account_id is not None:
        criteria.append(Application.candidate_account_id == filters.candidate_account_id)
    if filters.needs_attention is True:
        criteria.append(Application.needs_attention_since.is_not(None))
    elif filters.needs_attention is False:
        criteria.append(Application.needs_attention_since.is_(None))
    return criteria
