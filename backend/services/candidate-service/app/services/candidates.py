"""Candidate registration, profile and review business rules.

Every state change commits together with exactly one timeline entry. The acting
Session was resolved through identity-service (app/clients/identity.py); roles
are re-checked here independently of the router's require_role dependency.
"""

import base64
import binascii
import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import Select, delete, func, select, tuple_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock, utcnow
from app.core.config import Settings
from app.models.candidate_record import CandidateRecord
from app.models.candidate_timeline import CandidateTimelineEntry
from app.models.declined_retention import DeclinedErasureRetention
from app.models.enums import LifecycleState, TimelineEventType, ViewType
from app.schemas.candidate import CandidateProfileIn
from app.services.errors import (
    AlreadyRegistered,
    CoolingPeriodActive,
    Forbidden,
    NotACandidate,
    NotEditable,
    NotFound,
    TransitionNotPermitted,
    ValidationFailed,
)
from app.services.file_audit import FileViewAuditService
from app.services.lifecycle import LifecycleStateMachine, TransitionCause
from app.services.notifications import Notifier
from app.services.scheduling_data import withdraw_open_requests
from app.services.session import Role, Session
from app.services.timeline import TimelineService
from app.services.timeline_visibility import candidate_visible

logger = logging.getLogger(__name__)

DECLINE_MESSAGE_MAX_LENGTH = 2000

# Lifecycle states in which a candidate may edit their own profile (Requirement 2.3).
EDITABLE_STATES = frozenset(
    {
        LifecycleState.REGISTERED,
        LifecycleState.UNDER_REVIEW,
        LifecycleState.ONE_ON_ONE_SCHEDULED,
    }
)


DEFAULT_LIST_LIMIT = 25
MAX_LIST_LIMIT = 100


@dataclass(frozen=True)
class CandidateListPage:
    items: Sequence[CandidateRecord]
    next_cursor: str | None
    total: int


def encode_list_cursor(created_at: datetime, record_id: uuid.UUID) -> str:
    raw = f"{created_at.isoformat()}|{record_id}".encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_list_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
        created_at, record_id = raw.split("|")
        parsed = datetime.fromisoformat(created_at)
        if parsed.tzinfo is None:
            raise ValueError("naive timestamp")
        return parsed, uuid.UUID(record_id)
    except (ValueError, binascii.Error, UnicodeDecodeError) as exc:
        raise ValidationFailed("The cursor is invalid.", field="cursor") from exc


def _require_admin(session: Session) -> None:
    # Service-layer check, independent of the router's require_role dependency (9.1, 9.2).
    if not session.is_admin:
        raise Forbidden()


class CandidateService:
    def __init__(
        self,
        db: AsyncSession,
        notifier: Notifier,
        settings: Settings,
        clock: Clock = utcnow,
        audit: FileViewAuditService | None = None,
    ) -> None:
        self._db = db
        self._notifier = notifier
        self._settings = settings
        self._clock = clock
        self._lifecycle = LifecycleStateMachine()
        self._timeline = TimelineService(db)
        self._audit = audit or FileViewAuditService(db, settings, clock)

    def visible_records(
        self, *, session: Session, query: Select[CandidateRecord]
    ) -> Select[CandidateRecord]:
        """Row-level rule: admins see every record, anyone else only their own (9.3, 9.4).

        An erased record is invisible to everyone (candidate-file-and-admin-notes 13.16).
        """
        query = query.where(CandidateRecord.erased_at.is_(None))
        if session.is_admin:
            return query
        return query.where(CandidateRecord.account_identifier == session.account_identifier)

    async def get_visible_record(
        self, *, session: Session, record_id: uuid.UUID, lock: bool = False
    ) -> CandidateRecord:
        """Fetch one record by id: 404 when missing, 403 when not the caller's (2.2, 9.5)."""
        query = select(CandidateRecord).where(
            CandidateRecord.id == record_id, CandidateRecord.erased_at.is_(None)
        )
        if lock:
            # populate_existing: re-read the locked row, never a stale identity-map copy.
            query = query.with_for_update().execution_options(populate_existing=True)
        record = await self._db.scalar(query)
        if record is None:
            raise NotFound()
        if not session.is_admin and record.account_identifier != session.account_identifier:
            raise Forbidden()
        return record

    async def _current_record(self, account_identifier: str) -> CandidateRecord | None:
        return await self._db.scalar(
            select(CandidateRecord)
            .where(
                CandidateRecord.account_identifier == account_identifier,
                CandidateRecord.is_current.is_(True),
                CandidateRecord.erased_at.is_(None),
            )
            .with_for_update()
        )

    def _check_cooling_period(self, prior: CandidateRecord, now: datetime) -> None:
        """Reject re-registration until decline time + cooling period (7.3)."""
        # declined_at is always set on Declined; fall back to updated_at defensively.
        declined_at = prior.declined_at or prior.updated_at
        earliest = declined_at + self._settings.cooling_period
        if now < earliest:
            raise CoolingPeriodActive(earliest)

    async def _check_erased_retention(self, account_identifier: str, now: datetime) -> None:
        """Apply the cooling period to an account whose Declined record was erased (14.3).

        Expired retention rows are purged here, lazily (design D5).
        """
        cooling = self._settings.cooling_period
        await self._db.execute(
            delete(DeclinedErasureRetention).where(
                DeclinedErasureRetention.declined_at <= now - cooling
            )
        )
        retained = await self._db.scalar(
            select(DeclinedErasureRetention.declined_at)
            .where(DeclinedErasureRetention.account_identifier == account_identifier)
            .order_by(DeclinedErasureRetention.declined_at.desc())
            .limit(1)
        )
        if retained is not None and now < retained + cooling:
            await self._db.rollback()
            raise CoolingPeriodActive(retained + cooling)

    async def register(self, *, session: Session, profile: CandidateProfileIn) -> CandidateRecord:
        # The role was confirmed by identity-service when the session was resolved.
        if session.role is not Role.CANDIDATE:
            raise NotACandidate()
        now = self._clock()
        await self._check_erased_retention(session.account_identifier, now)
        event_type = TimelineEventType.REGISTERED
        prior = await self._current_record(session.account_identifier)
        if prior is not None:
            if prior.lifecycle_state is not LifecycleState.DECLINED:
                await self._db.rollback()  # release the row lock
                raise AlreadyRegistered()
            try:
                self._check_cooling_period(prior, now)
            except CoolingPeriodActive:
                await self._db.rollback()  # release the row lock
                raise
            # The prior Declined record stays intact as history; the new record
            # supersedes it as the account's current record (7.4).
            prior.is_current = False
            await self._db.flush()
            event_type = TimelineEventType.REREGISTERED

        record = CandidateRecord(
            id=uuid.uuid4(),
            account_identifier=session.account_identifier,
            is_current=True,
            lifecycle_state=LifecycleState.REGISTERED,
            created_at=now,
            updated_at=now,
            **profile.model_dump(),
        )
        self._db.add(record)
        try:
            await self._db.flush()
        except IntegrityError as exc:  # concurrent registration for the same account
            await self._db.rollback()
            raise AlreadyRegistered() from exc
        await self._timeline.append(
            record_id=record.id,
            event_type=event_type,
            from_state=None,
            to_state=LifecycleState.REGISTERED,
            actor_id=session.account_identifier,
            at=now,
        )
        await self._db.commit()
        return record

    async def read_own(self, *, session: Session) -> CandidateRecord:
        """The caller's current record (2.1); 404 when the account has not registered."""
        query = select(CandidateRecord).where(CandidateRecord.is_current.is_(True))
        record = await self._db.scalar(
            self.visible_records(session=session, query=query).where(
                CandidateRecord.account_identifier == session.account_identifier
            )
        )
        if record is None:
            raise NotFound()
        return record

    async def update_own_profile(
        self, *, session: Session, profile: CandidateProfileIn
    ) -> CandidateRecord:
        own = await self.read_own(session=session)
        # Re-fetch under a row lock through the ownership rule (2.6).
        record = await self.get_visible_record(session=session, record_id=own.id, lock=True)
        state = record.lifecycle_state
        if state not in EDITABLE_STATES:
            await self._db.rollback()  # release the row lock; nothing changed
            raise NotEditable(state)
        for name, value in profile.model_dump().items():
            setattr(record, name, value)
        record.updated_at = self._clock()
        await self._db.commit()
        return record

    async def list_review_queue(self, *, session: Session) -> Sequence[CandidateRecord]:
        """Under_Review records, oldest entry into review first (4.1).

        A record re-enters review when its Meeting is cancelled
        (one-on-one-scheduling 11.2), so it queues once, from its latest entry.
        Each listed record is recorded as a ``file`` view (design D4).
        """
        _require_admin(session)
        entered = (
            select(
                CandidateTimelineEntry.record_id,
                func.max(CandidateTimelineEntry.created_at).label("entered_at"),
            )
            .where(CandidateTimelineEntry.to_state == LifecycleState.UNDER_REVIEW)
            .group_by(CandidateTimelineEntry.record_id)
            .subquery()
        )
        result = await self._db.scalars(
            select(CandidateRecord)
            .join(entered, entered.c.record_id == CandidateRecord.id)
            .where(
                CandidateRecord.lifecycle_state == LifecycleState.UNDER_REVIEW,
                CandidateRecord.erased_at.is_(None),
            )
            .order_by(entered.c.entered_at, CandidateRecord.id)
        )
        records = result.all()
        await self._audit.record_many(
            admin_id=session.account_identifier,
            record_ids=[record.id for record in records],
            view_type=ViewType.FILE,
        )
        await self._audit.commit()
        return records

    async def list_candidates(
        self,
        *,
        session: Session,
        state: LifecycleState | None = None,
        name_contains: str | None = None,
        limit: int = DEFAULT_LIST_LIMIT,
        cursor: str | None = None,
    ) -> CandidateListPage:
        """Current, non-erased records by optional state and name substring
        (ui-integration-and-demo-readiness 6.1, 6.2, 6.11).

        Ordered by ``(created_at, id)`` with a keyset cursor, so repeated
        requests return the same sequence. ``limit=0`` returns only the total
        and records no view; otherwise each returned record is recorded as a
        ``file`` view, as the review queue does.
        """
        _require_admin(session)
        if not 0 <= limit <= MAX_LIST_LIMIT:
            raise ValidationFailed("limit must be between 0 and 100.", field="limit")
        if name_contains is not None and not 1 <= len(name_contains) <= 100:
            raise ValidationFailed("q must be 1 to 100 characters.", field="q")

        matching = self.visible_records(
            session=session,
            query=select(CandidateRecord).where(CandidateRecord.is_current.is_(True)),
        )
        if state is not None:
            matching = matching.where(CandidateRecord.lifecycle_state == state)
        if name_contains is not None:
            matching = matching.where(
                CandidateRecord.full_name.icontains(name_contains, autoescape=True)
            )

        total = await self._db.scalar(select(func.count()).select_from(matching.subquery()))
        if limit == 0:
            return CandidateListPage(items=[], next_cursor=None, total=total or 0)

        page = matching
        if cursor is not None:
            after_created, after_id = decode_list_cursor(cursor)
            page = page.where(
                tuple_(CandidateRecord.created_at, CandidateRecord.id)
                > tuple_(after_created, after_id)
            )
        rows = list(
            (
                await self._db.scalars(
                    page.order_by(CandidateRecord.created_at, CandidateRecord.id).limit(limit + 1)
                )
            ).all()
        )
        items = rows[:limit]
        next_cursor = (
            encode_list_cursor(items[-1].created_at, items[-1].id) if len(rows) > limit else None
        )
        await self._audit.record_many(
            admin_id=session.account_identifier,
            record_ids=[record.id for record in items],
            view_type=ViewType.FILE,
        )
        await self._audit.commit()
        return CandidateListPage(items=items, next_cursor=next_cursor, total=total or 0)

    async def load_record_admin(self, *, session: Session, record_id: uuid.UUID) -> CandidateRecord:
        """Any live record regardless of owner, unaudited; 404 when missing or erased."""
        _require_admin(session)
        return await self.get_visible_record(session=session, record_id=record_id)

    async def get_record_admin(self, *, session: Session, record_id: uuid.UUID) -> CandidateRecord:
        """Any record regardless of owner (4.5); 404 when it does not exist (4.6).

        Recorded as a ``file`` view (candidate-file-and-admin-notes 9.11).
        """
        record = await self.load_record_admin(session=session, record_id=record_id)
        await self._audit.record(
            admin_id=session.account_identifier, record_id=record.id, view_type=ViewType.FILE
        )
        await self._audit.commit()
        return record

    async def _transition(
        self,
        *,
        session: Session,
        record_id: uuid.UUID,
        target: LifecycleState,
        event_type: TimelineEventType,
        cause: TransitionCause | None = None,
        detail: dict[str, Any] | None = None,
    ) -> CandidateRecord:
        """Apply one admin-driven transition with its timeline entry, atomically.

        The row lock serializes concurrent transitions on one record: the second
        waits, re-reads the new state and is rejected by the transition table (3.7).
        A rejected transition changes nothing and appends no entry (3.3). The caller
        commits, so it can add fields to the same transaction.
        """
        _require_admin(session)
        record = await self.get_visible_record(session=session, record_id=record_id, lock=True)
        current = record.lifecycle_state
        try:
            self._lifecycle.transition(current, target, cause=cause)
        except TransitionNotPermitted:
            await self._db.rollback()  # release the row lock
            raise
        now = self._clock()
        record.lifecycle_state = target
        record.updated_at = now
        await self._timeline.append(
            record_id=record.id,
            event_type=event_type,
            from_state=current,
            to_state=target,
            actor_id=session.account_identifier,
            at=now,
            detail=detail,
        )
        return record

    async def move_to_review(self, *, session: Session, record_id: uuid.UUID) -> CandidateRecord:
        """Registered -> Under_Review (4.3); any other state is rejected (4.4)."""
        record = await self._transition(
            session=session,
            record_id=record_id,
            target=LifecycleState.UNDER_REVIEW,
            event_type=TimelineEventType.MOVED_TO_REVIEW,
        )
        await self._db.commit()
        return record

    async def approve_uncommitted(
        self,
        *,
        session: Session,
        record_id: uuid.UUID,
        event_type: TimelineEventType = TimelineEventType.APPROVED,
        detail: dict[str, Any] | None = None,
    ) -> CandidateRecord:
        """The approve transition without committing, so a caller can add to the transaction.

        One_on_One_Scheduled -> Approved_Active, only by explicit admin action (5.1, 3.5).
        """
        return await self._transition(
            session=session,
            record_id=record_id,
            target=LifecycleState.APPROVED_ACTIVE,
            event_type=event_type,
            detail=detail,
        )

    async def approve(self, *, session: Session, record_id: uuid.UUID) -> CandidateRecord:
        """One_on_One_Scheduled -> Approved_Active, only by explicit admin action (5.1, 3.5)."""
        record = await self.approve_uncommitted(session=session, record_id=record_id)
        await self._db.commit()
        return record

    async def decline_uncommitted(
        self,
        *,
        session: Session,
        record_id: uuid.UUID,
        message: str,
        event_type: TimelineEventType = TimelineEventType.DECLINED,
        detail: dict[str, Any] | None = None,
    ) -> CandidateRecord:
        """The decline transition without committing or notifying.

        Also withdraws an open scheduling request in the same transaction
        (one-on-one-scheduling 11.8). The caller commits, then calls
        ``notify_decline``.
        """
        _require_admin(session)
        message = message.strip()
        if not 1 <= len(message) <= DECLINE_MESSAGE_MAX_LENGTH:
            raise ValidationFailed(
                f"The message must be 1 to {DECLINE_MESSAGE_MAX_LENGTH} characters.",
                field="message",
            )
        record = await self._transition(
            session=session,
            record_id=record_id,
            target=LifecycleState.DECLINED,
            event_type=event_type,
            detail=detail,
        )
        record.decline_message = message
        record.declined_at = record.updated_at
        await withdraw_open_requests(
            self._db, record.id, session.account_identifier, record.updated_at
        )
        return record

    async def notify_decline(self, record: CandidateRecord) -> None:
        """Send the committed decline's message; a failure is logged, never raised (6.6)."""
        try:
            await self._notifier.notify_decline(
                account_id=record.account_identifier, message=record.decline_message or ""
            )
        except Exception:
            logger.exception("decline notification failed for record %s", record.id)

    async def decline(
        self, *, session: Session, record_id: uuid.UUID, message: str
    ) -> CandidateRecord:
        """Under_Review / One_on_One_Scheduled -> Declined with a candidate-visible message.

        The decline commits before the notification is issued; a notification
        failure is logged and never undoes it (6.6).
        """
        record = await self.decline_uncommitted(
            session=session, record_id=record_id, message=message
        )
        await self._db.commit()
        await self.notify_decline(record)
        return record

    async def get_timeline(
        self, *, session: Session, record_id: uuid.UUID
    ) -> Sequence[CandidateTimelineEntry]:
        """A record's timeline for an HL_Admin or the owning Candidate; 403 otherwise (8.5).

        An HL_Admin read is recorded as a ``timeline`` view (9.2). Anyone else gets only
        the Candidate-visible allow-list (4.4) and must render it as TimelineEntrySelf.
        """
        record = await self.get_visible_record(session=session, record_id=record_id)
        entries = await self._timeline.list_for_record(record_id=record.id)
        if not session.is_admin:
            return candidate_visible(entries)
        await self._audit.record(
            admin_id=session.account_identifier, record_id=record.id, view_type=ViewType.TIMELINE
        )
        await self._audit.commit()
        return entries
