"""A Candidate's Alert_Setting (job-alerts design "JobAlertSettingService").

The Candidate reads and changes their own setting only: the account always comes
from the session, never from a body or a path (6.3). The Stop_Link turns it off
without a sign-in and says nothing about why a link failed (4.2, 4.5). An
HL_Admin reads it and has no write (6.1, 6.2). Every method checks the role again
after the router (NFR 2.1).

No row means "on": a Candidate who became eligible before the row existed, or
whose row the next snapshot sync has not created yet, is treated as on (4.6).
"""

import enum
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, literal, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.jobs import OPEN_STATUS
from app.models.candidate_snapshot import CandidateSnapshot
from app.models.job_alert import JobAlert, JobAlertItem, JobAlertSetting
from app.models.job_snapshot import JobSnapshot
from app.models.match_result import MatchResult
from app.models.matching_enums import Band
from app.services.errors import Forbidden, NotFound
from app.services.job_alert_token import verify_stop_token
from app.services.session import Role, Session

Clock = Callable[[], datetime]


class StopOutcome(enum.StrEnum):
    STOPPED = "stopped"
    INVALID = "invalid"


@dataclass(frozen=True)
class OwnSetting:
    enabled: bool


@dataclass(frozen=True)
class AdminSetting:
    enabled: bool
    last_sent_at: datetime | None


async def ensure_setting_row(
    db: AsyncSession, *, account_identifier: str, record_id: str, at: datetime
) -> None:
    """Create the setting ``on`` for a newly eligible Candidate; never change a row (4.6).

    Runs in the caller's transaction (the snapshot sync), so the row and the
    snapshot that made the Candidate eligible are committed together.
    """
    await db.execute(
        insert(JobAlertSetting)
        .values(
            account_identifier=account_identifier,
            record_id=record_id,
            enabled=True,
            changed_at=at,
            created_at=at,
        )
        .on_conflict_do_nothing(index_elements=[JobAlertSetting.account_identifier])
    )


class JobAlertSettingService:
    def __init__(
        self,
        db: AsyncSession,
        *,
        link_secret: str | None,
        clock: Clock = lambda: datetime.now(UTC),
    ) -> None:
        self._db = db
        self._link_secret = link_secret
        self._clock = clock

    # --- Candidate ------------------------------------------------------------------

    async def get_own(self, session: Session) -> OwnSetting:
        _require(session, Role.CANDIDATE)
        enabled = await self._db.scalar(
            select(JobAlertSetting.enabled).where(
                JobAlertSetting.account_identifier == session.account_identifier
            )
        )
        return OwnSetting(enabled=True if enabled is None else enabled)

    async def set_own(self, session: Session, enabled: bool) -> OwnSetting:
        """Change the Candidate's own setting; on again suppresses today's pairs (4.3, 4.4).

        A Candidate with no snapshot yet (no confirmed CV) has no record to attach
        the setting to: 404, and the setting can be chosen once the CV is confirmed.
        """
        _require(session, Role.CANDIDATE)
        account = session.account_identifier
        now = self._clock()
        try:
            row = await self._db.scalar(
                select(JobAlertSetting)
                .where(JobAlertSetting.account_identifier == account)
                .with_for_update()
            )
            if row is None:
                record_id = await self._db.scalar(
                    select(CandidateSnapshot.record_id).where(
                        CandidateSnapshot.account_identifier == account
                    )
                )
                if record_id is None:
                    raise NotFound()
                self._db.add(
                    JobAlertSetting(
                        account_identifier=account,
                        record_id=record_id,
                        enabled=enabled,
                        changed_at=now,
                        created_at=now,
                    )
                )
            elif row.enabled != enabled:
                if enabled:
                    # Only a change from off to on: while on, a new pair waits for
                    # the next run and must not be hidden here.
                    await self._suppress_current_pairs(account, now)
                row.enabled = enabled
                row.changed_at = now
            await self._db.commit()
        except Exception:
            await self._db.rollback()
            raise
        return OwnSetting(enabled=enabled)

    async def _suppress_current_pairs(self, account: str, now: datetime) -> None:
        """Mark the Candidate's current Recommended pairs on Open jobs as never to send (4.4).

        Only pairs with no item yet: an item already pending, sent or applied keeps
        its state, so nothing is sent twice and nothing waiting is lost.
        """
        pairs = (
            select(
                CandidateSnapshot.account_identifier,
                MatchResult.job_id,
                literal("suppressed"),
                literal(now),
            )
            .join(MatchResult, MatchResult.record_id == CandidateSnapshot.record_id)
            .join(JobSnapshot, JobSnapshot.job_id == MatchResult.job_id)
            .where(
                CandidateSnapshot.account_identifier == account,
                MatchResult.band == Band.RECOMMENDED,
                MatchResult.stale.is_(False),
                JobSnapshot.status == OPEN_STATUS,
            )
        )
        await self._db.execute(
            insert(JobAlertItem)
            .from_select(["account_identifier", "job_id", "state", "discovered_at"], pairs)
            .on_conflict_do_nothing(
                index_elements=[JobAlertItem.account_identifier, JobAlertItem.job_id]
            )
        )

    # --- Stop_Link (no sign-in) -----------------------------------------------------

    async def stop(self, token: str) -> StopOutcome:
        """Turn alerts off for the account a valid Stop_Link names (4.2).

        Altered, expired, wrong purpose, an unknown account, or no secret
        configured: no change and the same ``invalid`` (4.5). Following a valid
        link again is ``stopped`` again.
        """
        if not (self._link_secret or "").strip():
            return StopOutcome.INVALID
        now = self._clock()
        account = verify_stop_token(token, secret=self._link_secret or "", now=now)
        if account is None:
            return StopOutcome.INVALID
        try:
            row = await self._db.scalar(
                select(JobAlertSetting)
                .where(JobAlertSetting.account_identifier == account)
                .with_for_update()
            )
            if row is not None:
                if row.enabled:
                    row.enabled = False
                    row.changed_at = now
            else:
                record_id = await self._db.scalar(
                    select(CandidateSnapshot.record_id).where(
                        CandidateSnapshot.account_identifier == account
                    )
                )
                if record_id is None:
                    await self._db.rollback()
                    return StopOutcome.INVALID
                self._db.add(
                    JobAlertSetting(
                        account_identifier=account,
                        record_id=record_id,
                        enabled=False,
                        changed_at=now,
                        created_at=now,
                    )
                )
            await self._db.commit()
        except Exception:
            await self._db.rollback()
            raise
        return StopOutcome.STOPPED

    # --- HL_Admin (read only) -------------------------------------------------------

    async def get_for_admin(self, session: Session, record_id: str) -> AdminSetting:
        """Whether a Candidate gets alerts and when the last one went out (6.1)."""
        _require(session, Role.HL_ADMIN)
        account = await self._db.scalar(
            select(CandidateSnapshot.account_identifier).where(
                CandidateSnapshot.record_id == record_id
            )
        )
        if account is None:
            account = await self._db.scalar(
                select(JobAlertSetting.account_identifier).where(
                    JobAlertSetting.record_id == record_id
                )
            )
        if account is None:
            raise NotFound()
        enabled = await self._db.scalar(
            select(JobAlertSetting.enabled).where(JobAlertSetting.account_identifier == account)
        )
        last_sent_at = await self._db.scalar(
            select(func.max(JobAlert.sent_at)).where(
                JobAlert.account_identifier == account, JobAlert.state == "sent"
            )
        )
        return AdminSetting(enabled=True if enabled is None else enabled, last_sent_at=last_sent_at)

    # --- snapshot sync ------------------------------------------------------------------

    async def ensure_row(self, account_identifier: str, record_id: str) -> None:
        await ensure_setting_row(
            self._db, account_identifier=account_identifier, record_id=record_id, at=self._clock()
        )


def _require(session: Session, role: Role) -> None:
    if session.role is not role:
        raise Forbidden()
