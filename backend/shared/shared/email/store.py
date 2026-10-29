"""Delivery_State and the bookkeeping seam behind it.

The engine stores a SHA-256 digest of the caller's Idempotency_Key, never the key
itself (an owning service may derive its key from a token), and the state has
no field that could hold a token or message content.
"""

import enum
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Protocol


class DeliveryStatus(enum.StrEnum):
    QUEUED = "Queued"
    ACCEPTED = "Accepted"
    SENT = "Sent"
    FAILED = "Failed"


TERMINAL_STATUSES = frozenset({DeliveryStatus.SENT, DeliveryStatus.FAILED})


def utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class DeliveryState:
    idempotency_key: str  # digest of the caller's key
    status: DeliveryStatus
    attempts: int
    template_id: str
    recipient_ref: str  # minimized recipient reference, never the address
    correlation_ref: str
    actor_id: str | None
    outcome: str | None  # last attempt summary; never message content
    created_at: datetime
    updated_at: datetime

    @property
    def is_terminal(self) -> bool:
        return self.status in TERMINAL_STATUSES

    def advance(
        self,
        status: DeliveryStatus,
        *,
        at: datetime,
        attempts: int | None = None,
        outcome: str | None,
    ) -> "DeliveryState":
        return replace(
            self,
            status=status,
            attempts=self.attempts if attempts is None else attempts,
            outcome=outcome,
            updated_at=at,
        )


class DeliveryStore(Protocol):
    async def find_active(
        self, idempotency_key: str, *, within_seconds: int
    ) -> DeliveryState | None:
        """Return the state for ``idempotency_key`` created within the last ``within_seconds``."""
        ...

    async def upsert(self, state: DeliveryState) -> None: ...


class InMemoryDeliveryStore:
    """Process-local store for tests and local runs without a database."""

    def __init__(self, *, clock: Callable[[], datetime] = utc_now) -> None:
        self._clock = clock
        self._states: dict[str, DeliveryState] = {}

    async def find_active(
        self, idempotency_key: str, *, within_seconds: int
    ) -> DeliveryState | None:
        state = self._states.get(idempotency_key)
        if state is None or state.created_at < self._clock() - timedelta(seconds=within_seconds):
            return None
        return state

    async def upsert(self, state: DeliveryState) -> None:
        self._states[state.idempotency_key] = state

    @property
    def states(self) -> tuple[DeliveryState, ...]:
        return tuple(self._states.values())
