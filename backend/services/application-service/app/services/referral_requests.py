"""ReferralRequestService: create, the role-scoped reads, forward, decline and respond.

Same shape as ``ApplicationService``: peers are called before the atomic write and
never inside a held transaction; every fact a decision needs is re-read from the
owning service's contract on that call (1.3, 1.4); the row and its Referral_History
entry are written in one commit; each method re-checks the caller's role and
applies its own row filter, independently of the router dependency (10.1).
"""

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
from app.models.enums import MAX_PAGE_SIZE, ReferralActorKind, ReferralStatus
from app.models.referral_request import ReferralRequest, ReferralRequestHistoryEntry
from app.schemas.referral_admin import (
    AdminReferralRequestPage,
    ReferralHistoryAdminRead,
    ReferralRequestAdminDetail,
    ReferralRequestAdminListItem,
)
from app.schemas.referral_candidate import (
    ReferralHistoryCandidateRead,
    ReferralRequestCandidatePage,
    ReferralRequestCandidateRead,
)
from app.schemas.referral_referrer import (
    ReferralRequestReferrerRead,
    ReferrerReferralRequestPage,
)
from app.services.applications import decode_cursor, encode_cursor
from app.services.errors import (
    DependencyUnavailable,
    ExistingReferralRequest,
    Forbidden,
    JobNotOpenForReferral,
    JobNotReferralJob,
    NotFound,
    ReferralNotAvailable,
    ReferralRequestActive,
    ReferralRequestAnswered,
    TransitionNotPermitted,
    ValidationFailed,
)
from app.services.referral_notifications import ReferralNotifier
from app.services.referral_transitions import TERMINAL, decide, role_may_target
from app.services.session import Role, Session

logger = logging.getLogger(__name__)

_UNIQUE_PAIR = "uq_referral_request_candidate_job"
CONSENT_FIELD = "consent_acknowledgement"


def _utc(value: datetime) -> datetime:
    """One time representation in every response: UTC with its offset (5.12)."""
    return value.astimezone(UTC)


def _candidate_read(row: ReferralRequest, job: JobSnapshot | None) -> ReferralRequestCandidateRead:
    return ReferralRequestCandidateRead(
        id=row.id,
        job_id=row.job_id,
        status=row.status,
        created_at=_utc(row.created_at),
        status_changed_at=_utc(row.status_changed_at),
        job_title=job.title if job is not None else None,
        job_company_name=job.company_name if job is not None else None,
        job_details_available=job is not None,
    )


def _admin_item(
    row: ReferralRequest, job: JobSnapshot | None, candidate: CandidateSummary | None
) -> ReferralRequestAdminListItem:
    return ReferralRequestAdminListItem(
        id=row.id,
        job_id=row.job_id,
        candidate_account_id=row.candidate_account_id,
        status=row.status,
        created_at=_utc(row.created_at),
        status_changed_at=_utc(row.status_changed_at),
        job_title=job.title if job is not None else None,
        job_company_name=job.company_name if job is not None else None,
        job_details_available=job is not None,
        candidate_full_name=candidate.full_name if candidate is not None else None,
        candidate_details_available=candidate is not None,
    )


def _referrer_read(
    row: ReferralRequest, job: JobSnapshot | None, candidate: CandidateSummary | None
) -> ReferralRequestReferrerRead:
    assert row.forwarded_at is not None  # only Forwarded_Requests reach a Referrer
    return ReferralRequestReferrerRead(
        id=row.id,
        status=row.status,
        forwarded_at=_utc(row.forwarded_at),
        job_id=row.job_id,
        job_title=job.title if job is not None else None,
        job_company_name=job.company_name if job is not None else None,
        job_details_available=job is not None,
        # The full name only, from the Candidate_Contract; never another source (8.5).
        candidate_full_name=candidate.full_name if candidate is not None else None,
        candidate_details_available=candidate is not None,
    )


@dataclass(frozen=True)
class ReferralAdminFilters:
    """Optional, AND-combined; the created range is inclusive at both ends (6.1)."""

    status: ReferralStatus | None = None
    job_id: uuid.UUID | None = None
    candidate_account_id: uuid.UUID | None = None
    created_from: datetime | None = None
    created_to: datetime | None = None

    def criteria(self) -> list[ColumnElement[bool]]:
        if (
            self.created_from is not None
            and self.created_to is not None
            and self.created_from > self.created_to
        ):
            raise ValidationFailed(
                ["created_from", "created_to"], "The created range starts after it ends."
            )
        found: list[ColumnElement[bool]] = []
        if self.status is not None:
            found.append(ReferralRequest.status == self.status)
        if self.job_id is not None:
            found.append(ReferralRequest.job_id == self.job_id)
        if self.candidate_account_id is not None:
            found.append(ReferralRequest.candidate_account_id == self.candidate_account_id)
        if self.created_from is not None:
            found.append(ReferralRequest.created_at >= self.created_from)
        if self.created_to is not None:
            found.append(ReferralRequest.created_at <= self.created_to)
        return found


def _lookup[K, V](found: dict[K, V] | None, key: K) -> V | None:
    return None if found is None else found.get(key)


def _existing_conflict(request: ReferralRequest) -> ExistingReferralRequest:
    """The pair's one request already exists: Active or Answered by its status (2.2, 2.3)."""
    kind = ReferralRequestAnswered if request.status in TERMINAL else ReferralRequestActive
    return kind(str(request.id), request.status.value)


class ReferralRequestService:
    def __init__(
        self,
        db: AsyncSession,
        jobs: JobClient,
        candidates: CandidateClient,
        clock: Clock,
        notifier: ReferralNotifier | None = None,
    ) -> None:
        self._db = db
        self._jobs = jobs
        self._candidates = candidates
        self._clock = clock
        self._notifier = notifier

    # --- Create -----------------------------------------------------------------

    async def create_own(
        self, session: Session, credentials: str, job_id: uuid.UUID, consent: bool
    ) -> ReferralRequestCandidateRead:
        """``create``, returned in the Candidate representation with the Job read for it."""
        request, job = await self._create(session, credentials, job_id, consent)
        return _candidate_read(request, job)

    async def create(
        self, session: Session, credentials: str, job_id: uuid.UUID, consent: bool
    ) -> ReferralRequest:
        request, _ = await self._create(session, credentials, job_id, consent)
        return request

    async def _create(
        self, session: Session, credentials: str, job_id: uuid.UUID, consent: bool
    ) -> tuple[ReferralRequest, JobSnapshot]:
        """Create the caller's one Referral_Request for an open Referral_Job.

        Checks run in the order of 1.13: consent (validation), Candidate eligibility,
        Job not found, not a Referral_Job, an existing request (which wins over a
        closed job, 2.8), Job not open. Both peers are read on every call and any
        failure is Dependency_Unavailable with nothing written (1.14, 2.9, 11.6).
        No score is consulted (1.11); the Candidate and Role come from the Session
        only (1.12).
        """
        _require(session, Role.CANDIDATE)
        if consent is not True:
            raise ValidationFailed([CONSENT_FIELD], "Consent is required to request a referral.")

        existing = await self._find_pair(session.account_id, job_id)
        await self._db.commit()  # no transaction is held across the peer calls

        lifecycle = await self._candidates.get_own_lifecycle(credentials)
        if isinstance(lifecycle, Unavailable):
            raise DependencyUnavailable()
        if not isinstance(lifecycle, LifecycleState) or lifecycle.value != APPROVED_ACTIVE:
            raise ReferralNotAvailable()
        try:
            job = await self._jobs.get_job(job_id)
        except JobUnavailableError as exc:
            raise DependencyUnavailable() from exc
        if job is None:
            raise NotFound()
        if not job.is_referral:
            raise JobNotReferralJob()
        if existing is not None:
            raise _existing_conflict(existing)
        if not job.is_open:
            raise JobNotOpenForReferral()

        now = self._clock()
        request = ReferralRequest(
            id=uuid.uuid4(),
            candidate_account_id=session.account_id,
            job_id=job_id,
            status=ReferralStatus.REQUESTED,
            created_at=now,
            status_changed_at=now,
        )
        self._db.add(request)
        try:
            await self._db.flush()
            self._db.add(
                ReferralRequestHistoryEntry(
                    request_id=request.id,
                    from_status=None,
                    to_status=ReferralStatus.REQUESTED,
                    actor_id=str(session.account_id),
                    actor_kind=ReferralActorKind.CANDIDATE,
                    created_at=now,
                )
            )
            await self._db.commit()
        except IntegrityError as exc:
            await self._db.rollback()
            if _UNIQUE_PAIR not in str(exc.orig):
                raise
            # A concurrent create won: every other request gets its conflict (2.4).
            winner = await self._find_pair(session.account_id, job_id)
            await self._db.commit()
            if winner is None:
                raise
            raise _existing_conflict(winner) from None
        await self._notify_created(request)
        return request, job

    # --- Candidate reads --------------------------------------------------------

    async def list_own(
        self, session: Session, cursor: str | None, limit: int
    ) -> ReferralRequestCandidatePage:
        """The caller's own requests in every status, newest change first (5.1-5.4).

        Reads only this service's data and the Job contract: never the Candidate
        contract, so a non-approved Candidate or an unavailable candidate-service
        still sees them (5.10, 5.11).
        """
        _require(session, Role.CANDIDATE)
        own = ReferralRequest.candidate_account_id == session.account_id
        rows, next_cursor = await self._page(select(ReferralRequest).where(own), cursor, limit)
        total = await self._db.scalar(select(func.count()).select_from(ReferralRequest).where(own))
        jobs = await self._jobs_for(rows)
        return ReferralRequestCandidatePage(
            items=[_candidate_read(row, _lookup(jobs, row.job_id)) for row in rows],
            next_cursor=next_cursor,
            total_count=int(total or 0),
        )

    async def get_own(
        self, session: Session, request_id: uuid.UUID
    ) -> ReferralRequestCandidateRead:
        _require(session, Role.CANDIDATE)
        row = await self._own(session, ReferralRequest.id == request_id)
        jobs = await self._jobs_for([row])
        return _candidate_read(row, _lookup(jobs, row.job_id))

    async def get_own_for_job(
        self, session: Session, job_id: uuid.UUID
    ) -> ReferralRequestCandidateRead:
        """NotFound when the caller has no request for the job (5.5)."""
        _require(session, Role.CANDIDATE)
        row = await self._own(session, ReferralRequest.job_id == job_id)
        jobs = await self._jobs_for([row])
        return _candidate_read(row, _lookup(jobs, row.job_id))

    async def own_history(
        self, session: Session, request_id: uuid.UUID
    ) -> list[ReferralHistoryCandidateRead]:
        """New status, actor Role and time only: no actor id, no previous status (4.4)."""
        _require(session, Role.CANDIDATE)
        row = await self._own(session, ReferralRequest.id == request_id)
        entries = await self._history(row.id)
        await self._db.commit()
        return [
            ReferralHistoryCandidateRead(
                to_status=entry.to_status,
                actor_kind=entry.actor_kind,
                created_at=_utc(entry.created_at),
            )
            for entry in entries
        ]

    async def _own(self, session: Session, criterion: ColumnElement[bool]) -> ReferralRequest:
        """Another Candidate's row and a missing row are the same NotFound (4.5, 5.8)."""
        row = await self._db.scalar(
            select(ReferralRequest).where(
                criterion, ReferralRequest.candidate_account_id == session.account_id
            )
        )
        if row is None:
            await self._db.commit()
            raise NotFound()
        return row

    # --- HL_Admin reads ---------------------------------------------------------

    async def list_admin(
        self,
        session: Session,
        filters: ReferralAdminFilters,
        cursor: str | None,
        limit: int,
    ) -> AdminReferralRequestPage:
        """Every request matching the filters, newest change first (6.1-6.4).

        The page is enriched with one batched Job read and one batched candidate
        lookup (6.7); each degrades on its own (6.8).
        """
        _require(session, Role.HL_ADMIN)
        criteria = filters.criteria()
        rows, next_cursor = await self._page(
            select(ReferralRequest).where(*criteria), cursor, limit
        )
        total = await self._db.scalar(
            select(func.count()).select_from(ReferralRequest).where(*criteria)
        )
        requested = await self._db.scalar(
            select(func.count())
            .select_from(ReferralRequest)
            .where(*criteria, ReferralRequest.status == ReferralStatus.REQUESTED)
        )
        jobs = await self._jobs_for(rows)
        candidates = await self._candidates_for(rows)
        return AdminReferralRequestPage(
            items=[
                _admin_item(
                    row,
                    _lookup(jobs, row.job_id),
                    _lookup(candidates, row.candidate_account_id),
                )
                for row in rows
            ],
            next_cursor=next_cursor,
            total_count=int(total or 0),
            requested_count=int(requested or 0),
        )

    async def get_admin(
        self, session: Session, request_id: uuid.UUID
    ) -> ReferralRequestAdminDetail:
        _require(session, Role.HL_ADMIN)
        row = await self._db.scalar(select(ReferralRequest).where(ReferralRequest.id == request_id))
        if row is None:
            await self._db.commit()
            raise NotFound()
        return await self.admin_detail(row)

    async def admin_detail(self, row: ReferralRequest) -> ReferralRequestAdminDetail:
        """Fields, full history, Job and Candidate context of one request (6.5, 6.8)."""
        entries = await self._history(row.id)
        jobs = await self._jobs_for([row])
        job = _lookup(jobs, row.job_id)
        outcome = await self._candidates.get_candidate_summary(row.candidate_account_id)
        candidate = outcome if isinstance(outcome, CandidateSummary) else None
        item = _admin_item(row, job, candidate)
        return ReferralRequestAdminDetail(
            **item.model_dump(),
            job_is_open=job.is_open if job is not None else None,
            job_source=job.source if job is not None else None,
            candidate_record_id=candidate.record_id if candidate is not None else None,
            candidate_lifecycle_state=(
                candidate.lifecycle_state if candidate is not None else None
            ),
            owning_referrer_account_id=row.owning_referrer_account_id,
            forwarded_at=_utc(row.forwarded_at) if row.forwarded_at is not None else None,
            history=[
                ReferralHistoryAdminRead(
                    from_status=entry.from_status,
                    to_status=entry.to_status,
                    actor_account_id=uuid.UUID(entry.actor_id),
                    actor_kind=entry.actor_kind,
                    created_at=_utc(entry.created_at),
                )
                for entry in entries
            ],
        )

    async def forward_admin(
        self, session: Session, request_id: uuid.UUID
    ) -> ReferralRequestAdminDetail:
        return await self.admin_detail(await self.forward(session, request_id))

    async def decline_admin_detail(
        self, session: Session, request_id: uuid.UUID
    ) -> ReferralRequestAdminDetail:
        return await self.admin_detail(await self.decline_admin(session, request_id))

    # --- Referrer reads ---------------------------------------------------------

    async def list_referrer(
        self,
        session: Session,
        status_filter: ReferralStatus | None,
        cursor: str | None,
        limit: int,
    ) -> ReferrerReferralRequestPage:
        """The caller's own Forwarded_Requests in every status, newest forward first (8.1-8.3)."""
        _require(session, Role.REFERRER)
        criteria = self._referrer_scope(session)
        if status_filter is not None:
            criteria.append(ReferralRequest.status == status_filter)
        rows, next_cursor = await self._page(
            select(ReferralRequest).where(*criteria), cursor, limit, by_forwarded=True
        )
        total = await self._db.scalar(
            select(func.count()).select_from(ReferralRequest).where(*criteria)
        )
        jobs = await self._jobs_for(rows)
        candidates = await self._candidates_for(rows)
        return ReferrerReferralRequestPage(
            items=[
                _referrer_read(
                    row,
                    _lookup(jobs, row.job_id),
                    _lookup(candidates, row.candidate_account_id),
                )
                for row in rows
            ],
            next_cursor=next_cursor,
            total_count=int(total or 0),
        )

    async def get_referrer(
        self, session: Session, request_id: uuid.UUID
    ) -> ReferralRequestReferrerRead:
        """Unforwarded, another Referrer's and missing rows are the same NotFound (8.7)."""
        _require(session, Role.REFERRER)
        row = await self._db.scalar(
            select(ReferralRequest).where(
                ReferralRequest.id == request_id, *self._referrer_scope(session)
            )
        )
        if row is None:
            await self._db.commit()
            raise NotFound()
        return await self.referrer_view(row)

    async def referrer_view(self, row: ReferralRequest) -> ReferralRequestReferrerRead:
        jobs = await self._jobs_for([row])
        outcome = await self._candidates.get_candidate_summary(row.candidate_account_id)
        candidate = outcome if isinstance(outcome, CandidateSummary) else None
        return _referrer_read(row, _lookup(jobs, row.job_id), candidate)

    async def respond_referrer(
        self, session: Session, request_id: uuid.UUID, outcome: ReferralStatus
    ) -> ReferralRequestReferrerRead:
        return await self.referrer_view(await self.respond(session, request_id, outcome))

    @staticmethod
    def _referrer_scope(session: Session) -> list[ColumnElement[bool]]:
        """Forwarded_Requests whose stored Owning_Referrer is the caller (8.1, 10.12)."""
        return [
            ReferralRequest.owning_referrer_account_id == session.account_id,
            ReferralRequest.forwarded_at.is_not(None),
        ]

    # --- Shared read helpers ----------------------------------------------------

    async def _history(self, request_id: uuid.UUID) -> Sequence[ReferralRequestHistoryEntry]:
        """Ascending by timestamp, ties broken by append order (4.3)."""
        result = await self._db.scalars(
            select(ReferralRequestHistoryEntry)
            .where(ReferralRequestHistoryEntry.request_id == request_id)
            .order_by(ReferralRequestHistoryEntry.created_at, ReferralRequestHistoryEntry.id)
        )
        return result.all()

    async def _page(
        self,
        query: Select[ReferralRequest],
        cursor: str | None,
        limit: int,
        *,
        by_forwarded: bool = False,
    ) -> tuple[list[ReferralRequest], str | None]:
        """One keyset page ordered by ``(sort DESC, id DESC)``.

        ``sort`` is ``status_changed_at`` (Candidate and HL_Admin, 5.1, 6.2) or
        ``forwarded_at`` (Referrer, 8.1).
        """
        sort = ReferralRequest.forwarded_at if by_forwarded else ReferralRequest.status_changed_at
        limit = max(1, min(limit, MAX_PAGE_SIZE))
        if cursor is not None:
            before_at, before_id = decode_cursor(cursor)
            query = query.where(
                (sort < before_at) | ((sort == before_at) & (ReferralRequest.id < before_id))
            )
        result = await self._db.scalars(
            query.order_by(sort.desc(), ReferralRequest.id.desc()).limit(limit + 1)
        )
        rows = list(result.all())
        next_cursor = None
        if len(rows) > limit:
            rows = rows[:limit]
            last = rows[-1]
            stamp = last.forwarded_at if by_forwarded else last.status_changed_at
            assert stamp is not None  # the Referrer's list holds only forwarded rows
            next_cursor = encode_cursor(stamp, last.id)
        return rows, next_cursor

    async def _jobs_for(
        self, rows: Sequence[ReferralRequest]
    ) -> dict[uuid.UUID, JobSnapshot] | None:
        """One batched Job request per page; None when the contract is unavailable (5.7)."""
        await self._db.commit()  # no transaction is held across the peer call
        if not rows:
            return {}
        try:
            return await self._jobs.get_jobs([row.job_id for row in rows])
        except JobUnavailableError:
            return None

    async def _candidates_for(
        self, rows: Sequence[ReferralRequest]
    ) -> dict[uuid.UUID, CandidateSummary] | None:
        """One batched candidate lookup per page; None when it is unavailable (6.7, 6.8)."""
        if not rows:
            return {}
        try:
            return await self._candidates.lookup_candidates(
                [row.candidate_account_id for row in rows]
            )
        except CandidateUnavailableError:
            return None

    # --- Transitions --------------------------------------------------------------

    async def forward(self, session: Session, request_id: uuid.UUID) -> ReferralRequest:
        """HL_Admin: Requested to Sent_To_Referrer, storing the Owning_Referrer (7.1).

        The Job is read at call time and must be an open Referral_Job (7.3, 7.4);
        any contract failure is Dependency_Unavailable (7.5). A status that does not
        permit forwarding is rejected without calling the Job contract (7.11).
        """
        _require(session, Role.HL_ADMIN)
        return await self.transition(session, request_id, ReferralStatus.SENT_TO_REFERRER)

    async def decline_admin(self, session: Session, request_id: uuid.UUID) -> ReferralRequest:
        """HL_Admin: Requested or Sent_To_Referrer to Declined; never reads the Job (7.6)."""
        _require(session, Role.HL_ADMIN)
        return await self.transition(session, request_id, ReferralStatus.DECLINED)

    async def respond(
        self, session: Session, request_id: uuid.UUID, outcome: ReferralStatus
    ) -> ReferralRequest:
        """The Owning_Referrer: Sent_To_Referrer to Referred or Declined (8.8, 8.9).

        Never reads the Job and never requires it to be open (8.10, A6).
        """
        _require(session, Role.REFERRER)
        return await self.transition(session, request_id, outcome)

    async def transition(
        self, session: Session, request_id: uuid.UUID, target: ReferralStatus
    ) -> ReferralRequest:
        """Apply one Referral_Transition_Table row for the caller's Role.

        1. A Role that no row permits to reach ``target`` is forbidden before the
           current status is looked at (3.12); the Candidate never transitions (3.3).
        2. The row is read within the caller's scope (a Referrer sees only their own
           Forwarded_Requests, 8.7); outside it, or missing, is NotFound (10.5).
        3. A move not in the table for the current status, including a same-status
           or terminal one, is TransitionNotPermitted with the current status (3.4,
           3.8), decided before any peer call (7.11).
        4. Forwarding reads the Job (outside any transaction), then the row is
           locked and re-checked, so concurrent transitions apply exactly one (3.7,
           8.13); the status change and its history entry commit together (3.6),
           with one Clock value for both (3.13).
        """
        actor = _actor_kind(session)
        if not role_may_target(actor, target):
            raise Forbidden()
        scope = self._transition_scope(session)

        current = await self._db.scalar(
            select(ReferralRequest).where(ReferralRequest.id == request_id, *scope)
        )
        await self._db.commit()
        if current is None:
            raise NotFound()
        if not decide(actor, current.status, target):
            raise TransitionNotPermitted(current.status.value)

        owning_referrer: uuid.UUID | None = None
        if target is ReferralStatus.SENT_TO_REFERRER:
            owning_referrer = await self._forward_target(current.job_id)

        row = await self._db.scalar(
            select(ReferralRequest)
            .where(ReferralRequest.id == request_id, *scope)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if row is None:
            await self._db.rollback()
            raise NotFound()
        previous = row.status
        if not decide(actor, previous, target):
            await self._db.rollback()  # release the lock; nothing changed (3.4, 3.7)
            raise TransitionNotPermitted(previous.value)

        now = self._clock()
        row.status = target
        row.status_changed_at = now
        if owning_referrer is not None and row.owning_referrer_account_id is None:
            # Set once, never cleared or re-pointed (7.7, 7.9).
            row.owning_referrer_account_id = owning_referrer
            row.forwarded_at = now
        self._db.add(
            ReferralRequestHistoryEntry(
                request_id=row.id,
                from_status=previous,
                to_status=target,
                actor_id=str(session.account_id),
                actor_kind=actor,
                created_at=now,
            )
        )
        await self._db.commit()
        await self._notify_transition(row)
        return row

    # --- Notifications (after commit only, 9.7) --------------------------------

    async def _notify_created(self, request: ReferralRequest) -> None:
        if self._notifier is None:
            return
        try:
            await self._notifier.request_created(request.id)
        except Exception:
            # Never changes the committed creation or the caller's result (9.10).
            logger.exception("referral created notification failed for %s", request.id)

    async def _notify_transition(self, row: ReferralRequest) -> None:
        """Only the transitions of 9.2 and 9.3 notify anyone (9.9)."""
        if self._notifier is None:
            return
        try:
            if row.status is ReferralStatus.SENT_TO_REFERRER:
                assert row.owning_referrer_account_id is not None
                await self._notifier.request_forwarded(row.id, row.owning_referrer_account_id)
            elif row.status in TERMINAL:
                await self._notifier.request_answered(
                    row.id, row.status, row.candidate_account_id, row.job_id
                )
        except Exception:
            logger.exception("referral notification failed for %s", row.id)

    async def _forward_target(self, job_id: uuid.UUID) -> uuid.UUID:
        """The Owning_Referrer of an open Referral_Job, read now (7.1, 7.3-7.5)."""
        try:
            job = await self._jobs.get_job(job_id)
        except JobUnavailableError as exc:
            raise DependencyUnavailable() from exc
        if job is None or not job.is_referral:
            # A Job id this service holds that job-service no longer reports as a
            # Referral_Job cannot be forwarded (7.4).
            raise JobNotReferralJob()
        if not job.is_open:
            raise JobNotOpenForReferral()
        return job.posted_by

    @staticmethod
    def _transition_scope(session: Session) -> list[ColumnElement[bool]]:
        """The row-level rule for a transition, independent of the router (10.1)."""
        if session.role is Role.REFERRER:
            return [ReferralRequest.owning_referrer_account_id == session.account_id]
        if session.role is Role.HL_ADMIN:
            return []
        return [ReferralRequest.candidate_account_id == session.account_id]

    async def _find_pair(self, account_id: uuid.UUID, job_id: uuid.UUID) -> ReferralRequest | None:
        return await self._db.scalar(
            select(ReferralRequest)
            .where(
                ReferralRequest.candidate_account_id == account_id,
                ReferralRequest.job_id == job_id,
            )
            .execution_options(populate_existing=True)
        )


_ACTOR_BY_ROLE = {
    Role.CANDIDATE: ReferralActorKind.CANDIDATE,
    Role.HL_ADMIN: ReferralActorKind.HL_ADMIN,
    Role.REFERRER: ReferralActorKind.REFERRER,
}


def _actor_kind(session: Session) -> ReferralActorKind:
    """The actor kind recorded on history, from the Session's Role only (3.10)."""
    return _ACTOR_BY_ROLE[session.role]


def _require(session: Session, role: Role) -> None:
    """The service-layer role check, independent of the router dependency (10.1)."""
    if session.role is not role:
        raise Forbidden()
