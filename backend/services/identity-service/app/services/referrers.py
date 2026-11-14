"""Referrer_Profile submission, edits, the HL approval decision and the standing reads.

Every user-facing method re-checks the caller's role here, independently of
the router's ``require_role`` dependency (referrers-and-jobs 16.1, 16.6).
"""

import logging
import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock, utcnow
from app.models.account import Account
from app.models.enums import ApprovalState, Role
from app.models.referrer_profile import ReferrerProfile
from app.schemas.referrer import ReferrerProfileAdmin, ReferrerProfileIn
from app.schemas.referrer_standing import (
    MAX_STANDING_BATCH,
    ReferrerStandingBatchRead,
    ReferrerStandingRead,
)
from app.services import audit
from app.services.audit import AuditService
from app.services.errors import (
    Forbidden,
    NotFound,
    ProfileAlreadyExists,
    ProfileNotEditable,
    ValidationFailed,
)
from app.services.referrer_approval import ApprovalAction, is_editable, next_state
from app.services.referrer_notifications import ReferrerNotifier
from app.services.referrer_standing import standing_from
from app.services.session import Session

logger = logging.getLogger(__name__)

PROFILE_FIELDS = ("full_name", "company_name", "job_title", "profile_url")


def _require(session: Session, role: Role) -> None:
    if session.role is not role:
        raise Forbidden()


def _admin_view(profile: ReferrerProfile, email: str) -> ReferrerProfileAdmin:
    return ReferrerProfileAdmin(
        account_id=profile.account_id,
        email=email,
        full_name=profile.full_name,
        company_name=profile.company_name,
        job_title=profile.job_title,
        profile_url=profile.profile_url,
        approval_state=profile.approval_state,
        decline_message=profile.decline_message,
        created_at=profile.created_at,
        decided_at=profile.decided_at,
        decided_by=profile.decided_by,
    )


class ReferrerService:
    def __init__(self, db: AsyncSession, notifier: ReferrerNotifier, clock: Clock = utcnow) -> None:
        self._db = db
        self._notifier = notifier
        self._clock = clock
        self._audit = AuditService(db, clock)

    # -- Referrer: own profile -------------------------------------------------

    async def submit_profile(self, *, session: Session, body: ReferrerProfileIn) -> ReferrerProfile:
        """Create the caller's profile in Pending_Approval with one audit entry, atomically."""
        _require(session, Role.REFERRER)
        if await self._db.get(ReferrerProfile, session.account_id) is not None:
            raise ProfileAlreadyExists()
        now = self._clock()
        profile = ReferrerProfile(
            account_id=session.account_id,
            full_name=body.full_name,
            company_name=body.company_name,
            job_title=body.job_title,
            profile_url=body.profile_url,
            approval_state=ApprovalState.PENDING_APPROVAL,
            created_at=now,
            updated_at=now,
        )
        self._db.add(profile)
        try:
            await self._db.flush()
        except IntegrityError as exc:
            # A concurrent submission won the primary key: never a second profile.
            await self._db.rollback()
            raise ProfileAlreadyExists() from exc
        await self._audit.record(
            action=audit.REFERRER_PROFILE_CREATED,
            actor_account_id=session.account_id,
            target_account_id=session.account_id,
            before=None,
            after={"approval_state": ApprovalState.PENDING_APPROVAL.value},
        )
        await self._db.commit()
        return profile

    async def read_own(self, *, session: Session) -> ReferrerProfile:
        _require(session, Role.REFERRER)
        profile = await self._db.get(ReferrerProfile, session.account_id)
        if profile is None:
            raise NotFound()
        return profile

    async def update_own(self, *, session: Session, body: ReferrerProfileIn) -> ReferrerProfile:
        """Apply an edit while Pending_Approval; the audit entry names fields, never values."""
        _require(session, Role.REFERRER)
        profile = await self._load_for_update(session.account_id)
        if not is_editable(profile.approval_state):
            raise ProfileNotEditable(profile.approval_state.value)
        changed = [name for name in PROFILE_FIELDS if getattr(profile, name) != getattr(body, name)]
        for name in changed:
            setattr(profile, name, getattr(body, name))
        profile.updated_at = self._clock()
        await self._audit.record(
            action=audit.REFERRER_PROFILE_UPDATED,
            actor_account_id=session.account_id,
            target_account_id=session.account_id,
            after={"changed_fields": changed},
        )
        await self._db.commit()
        return profile

    # -- HL_Admin: queue and decisions -------------------------------------------

    async def approval_queue(self, *, actor: Session) -> list[ReferrerProfileAdmin]:
        """Every Pending_Approval profile, oldest first, ties by account id."""
        _require(actor, Role.HL_ADMIN)
        rows = await self._db.execute(
            select(ReferrerProfile, Account.email)
            .join(Account, Account.id == ReferrerProfile.account_id)
            .where(ReferrerProfile.approval_state == ApprovalState.PENDING_APPROVAL)
            .order_by(ReferrerProfile.created_at.asc(), ReferrerProfile.account_id.asc())
        )
        return [_admin_view(profile, email) for profile, email in rows.tuples()]

    async def read_for_admin(
        self, *, actor: Session, account_id: uuid.UUID
    ) -> ReferrerProfileAdmin:
        _require(actor, Role.HL_ADMIN)
        row = (
            await self._db.execute(
                select(ReferrerProfile, Account.email)
                .join(Account, Account.id == ReferrerProfile.account_id)
                .where(ReferrerProfile.account_id == account_id)
            )
        ).first()
        if row is None:
            raise NotFound()
        profile, email = row.tuple()
        return _admin_view(profile, email)

    async def approve(self, *, actor: Session, account_id: uuid.UUID) -> ReferrerProfileAdmin:
        return await self._decide(actor, account_id, ApprovalAction.APPROVE, None)

    async def decline(
        self, *, actor: Session, account_id: uuid.UUID, message: str
    ) -> ReferrerProfileAdmin:
        trimmed = message.strip()
        if not 1 <= len(trimmed) <= 2000:
            raise ValidationFailed(
                "The decline message must be 1 to 2000 characters.", field="message"
            )
        return await self._decide(actor, account_id, ApprovalAction.DECLINE, trimmed)

    async def _decide(
        self,
        actor: Session,
        account_id: uuid.UUID,
        action: ApprovalAction,
        message: str | None,
    ) -> ReferrerProfileAdmin:
        _require(actor, Role.HL_ADMIN)
        # The row lock serializes concurrent decisions; the loser re-reads the
        # committed state and is rejected by the table (3.7).
        profile = await self._load_for_update(account_id)
        previous = profile.approval_state
        resulting = next_state(previous, action)
        now = self._clock()
        profile.approval_state = resulting
        profile.decline_message = message if resulting is ApprovalState.DECLINED else None
        profile.decided_at = now
        profile.decided_by = actor.account_id
        profile.updated_at = now
        await self._audit.record(
            action=audit.REFERRER_APPROVAL_CHANGED,
            actor_account_id=actor.account_id,
            target_account_id=account_id,
            before={"approval_state": previous.value},
            after={"approval_state": resulting.value},
        )
        await self._db.commit()
        account = await self._db.get(Account, account_id)
        view = _admin_view(profile, account.email if account else "")
        # After commit: a notification failure never undoes the decision (4.8).
        try:
            await self._notifier.notify_decision(
                account_id=account_id, state=resulting, decline_message=profile.decline_message
            )
        except Exception:
            logger.exception(
                "referrer decision notification failed for account %s (%d-character message)",
                account_id,
                len(message or ""),
            )
        return view

    # -- Internal: Referrer_Standing ---------------------------------------------

    async def standing(self, *, account_id: uuid.UUID) -> ReferrerStandingRead:
        result = standing_from(
            await self._db.get(Account, account_id),
            await self._db.get(ReferrerProfile, account_id),
        )
        if result is None:
            raise NotFound()
        return result

    async def standings(self, *, account_ids: Sequence[uuid.UUID]) -> ReferrerStandingBatchRead:
        unique = list(dict.fromkeys(account_ids))
        if len(unique) > MAX_STANDING_BATCH:
            raise ValidationFailed(
                f"At most {MAX_STANDING_BATCH} account ids per request.", field="account_ids"
            )
        if not unique:
            return ReferrerStandingBatchRead(items=[], not_found=[])
        accounts = {
            a.id: a for a in (await self._db.scalars(select(Account).where(Account.id.in_(unique))))
        }
        profiles = {
            p.account_id: p
            for p in await self._db.scalars(
                select(ReferrerProfile).where(ReferrerProfile.account_id.in_(unique))
            )
        }
        items: list[ReferrerStandingRead] = []
        not_found: list[uuid.UUID] = []
        for account_id in unique:
            mapped = standing_from(accounts.get(account_id), profiles.get(account_id))
            if mapped is None:
                not_found.append(account_id)
            else:
                items.append(mapped)
        return ReferrerStandingBatchRead(items=items, not_found=not_found)

    async def _load_for_update(self, account_id: uuid.UUID) -> ReferrerProfile:
        profile = await self._db.scalar(
            select(ReferrerProfile)
            .where(ReferrerProfile.account_id == account_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if profile is None:
            raise NotFound()
        return profile
