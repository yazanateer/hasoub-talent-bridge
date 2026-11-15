"""Internal contracts served to application-service (applications-external-flow).

candidate-service stays the source of truth for the candidate lifecycle.
application-service never reads this service's data; it asks through two
contracts, both behind the internal service key:

* **Lookup.** Record id, full name and lifecycle state of current, non-erased
  records, so an HL_Admin can tell whose application it is and open the file
  (7.11). Contact fields, notes, the one-on-one write-up and every assessment
  stay here: this module selects three columns and nothing else (12.8), and it
  never imports a note model.
* **Placement.** Approved_Active to Placed when an application reaches Hired
  (10.2). It goes through the same state machine and the same record-update path
  as every other lifecycle transition, with one ``placed`` timeline entry, and is
  idempotent on the candidate's state (10.3).
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock, utcnow
from app.models.candidate_record import CandidateRecord
from app.models.enums import LifecycleState, TimelineEventType
from app.services.errors import NotFound
from app.services.lifecycle import LifecycleStateMachine
from app.services.timeline import TimelineService


@dataclass(frozen=True)
class CandidateSummary:
    """The only candidate fields application-service may hold in a response."""

    account_identifier: uuid.UUID
    record_id: uuid.UUID
    full_name: str
    lifecycle_state: LifecycleState


@dataclass(frozen=True)
class LookupResult:
    items: Sequence[CandidateSummary]
    not_found: Sequence[uuid.UUID]


@dataclass(frozen=True)
class PlacementCommand:
    account_identifier: uuid.UUID
    application_id: uuid.UUID
    actor_id: str
    idempotency_key: str


@dataclass(frozen=True)
class PlacementResult:
    lifecycle_state: LifecycleState
    already_placed: bool


class PlacementNotPossible(Exception):
    """The candidate is neither Approved_Active nor Placed; nothing was changed (10.4)."""

    def __init__(self, current_state: LifecycleState) -> None:
        super().__init__(f"the candidate is {current_state.value}")
        self.current_state = current_state


class CandidateLookupService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def lookup(self, account_identifiers: Sequence[uuid.UUID]) -> LookupResult:
        """Current, non-erased records for the given accounts, in request order."""
        requested = list(dict.fromkeys(account_identifiers))
        rows = await self._db.execute(
            select(
                CandidateRecord.account_identifier,
                CandidateRecord.id,
                CandidateRecord.full_name,
                CandidateRecord.lifecycle_state,
            ).where(
                CandidateRecord.account_identifier.in_([str(i) for i in requested]),
                CandidateRecord.is_current.is_(True),
                CandidateRecord.erased_at.is_(None),
            )
        )
        found = {
            account: CandidateSummary(
                account_identifier=uuid.UUID(account),
                record_id=record_id,
                full_name=full_name,
                lifecycle_state=state,
            )
            for account, record_id, full_name, state in rows.all()
        }
        return LookupResult(
            items=[found[str(i)] for i in requested if str(i) in found],
            not_found=[i for i in requested if str(i) not in found],
        )


class PlacementIntegrationService:
    def __init__(self, db: AsyncSession, clock: Clock = utcnow) -> None:
        self._db = db
        self._clock = clock
        self._lifecycle = LifecycleStateMachine()
        self._timeline = TimelineService(db)

    async def place(self, command: PlacementCommand) -> PlacementResult:
        """Move the account's current record from Approved_Active to Placed.

        The record row is locked first, so concurrent or repeated requests
        serialize: the second sees ``Placed`` and returns ``already_placed``
        without a second transition or timeline entry (10.3). Any other state
        raises PlacementNotPossible and changes nothing (10.4). No current,
        non-erased record raises NotFound.
        """
        record = await self._db.scalar(
            select(CandidateRecord)
            .where(
                CandidateRecord.account_identifier == str(command.account_identifier),
                CandidateRecord.is_current.is_(True),
                CandidateRecord.erased_at.is_(None),
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if record is None:
            await self._db.rollback()
            raise NotFound("No current candidate record exists for this account.")
        current = record.lifecycle_state
        if current is LifecycleState.PLACED:
            await self._db.rollback()  # release the row lock; nothing changed
            return PlacementResult(lifecycle_state=current, already_placed=True)
        if current is not LifecycleState.APPROVED_ACTIVE:
            await self._db.rollback()
            raise PlacementNotPossible(current)

        target = self._lifecycle.transition(current, LifecycleState.PLACED)
        now = self._clock()
        record.lifecycle_state = target
        # Moves updated_at, so the matching ``since`` export sees the change.
        record.updated_at = now
        await self._timeline.append(
            record_id=record.id,
            event_type=TimelineEventType.PLACED,
            from_state=current,
            to_state=target,
            actor_id=command.actor_id,
            at=now,
            detail={
                "application_id": str(command.application_id),
                "idempotency_key": command.idempotency_key,
            },
        )
        await self._db.commit()
        return PlacementResult(lifecycle_state=target, already_placed=False)
