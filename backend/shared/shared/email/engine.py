"""DeliveryEngine: validation, idempotency, the Delivery_State machine and bounded retry.

``submit`` raises only before any Send_Attempt (EmailCapabilityError). Delivery
failures are recorded as a terminal ``Failed`` state, never raised. The engine
runs after the owning service has committed and holds no handle to that
transaction, so nothing here can roll it back.
"""

import hashlib
from collections.abc import Callable
from datetime import datetime

from .attachments import validate_attachments
from .errors import EmailValidationError, UnknownTemplateError
from .interface import EmailSender, OutcomeKind, SendOutcome
from .messages import PreparedMessage, RenderedMessage
from .observability import DeliveryLogSink, DeliveryRecord, LoggingDeliveryLogSink
from .store import DeliveryState, DeliveryStatus, DeliveryStore, utc_now
from .templates import TemplateRenderer

UNRESOLVED_RECIPIENT = "unresolved"
# Matches DeliveryRecordMixin.outcome.
MAX_OUTCOME_LENGTH = 255


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def recipient_ref(email: str | None) -> str:
    """A minimized reference that ties records for one address without storing it."""
    if not email:
        return UNRESOLVED_RECIPIENT
    return f"sha256:{digest(email.strip().lower())[:16]}"


class DeliveryEngine:
    def __init__(
        self,
        *,
        sender: EmailSender,
        renderer: TemplateRenderer,
        store: DeliveryStore,
        max_attempts: int,
        dedup_window_seconds: int,
        log_sink: DeliveryLogSink | None = None,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        self._sender = sender
        self._renderer = renderer
        self._store = store
        self._log_sink = log_sink if log_sink is not None else LoggingDeliveryLogSink()
        self._max_attempts = max_attempts
        self._dedup_window = dedup_window_seconds
        self._clock = clock
        # Keys being processed by this process, so concurrent duplicates never race.
        self._inflight: dict[str, DeliveryState] = {}

    @property
    def sender(self) -> EmailSender:
        return self._sender

    async def submit(self, prepared: PreparedMessage) -> DeliveryState:
        """Validate, dedup within the Dedup_Window, render, then attempt with bounded retry.

        Returns the resulting (or, for a duplicate, the existing) DeliveryState.
        An unresolved recipient is recorded as terminal ``Failed`` and then
        reported as an EmailValidationError naming ``recipient_email``.
        """
        missing = [
            name
            for name in ("recipient_email", "template_id", "idempotency_key")
            if not getattr(prepared, name)
        ]
        if "template_id" in missing or "idempotency_key" in missing:
            raise EmailValidationError(missing)
        if prepared.template_id not in self._renderer.registry.template_ids:
            raise UnknownTemplateError(prepared.template_id)
        # Before any Send_Attempt and before any Delivery_Record is written.
        if validate_attachments(prepared.attachments):
            raise EmailValidationError(["attachments"])

        key = digest(prepared.idempotency_key)
        if key in self._inflight:
            return self._inflight[key]
        now = self._clock()
        state = DeliveryState(
            idempotency_key=key,
            status=DeliveryStatus.QUEUED,
            attempts=0,
            template_id=prepared.template_id,
            recipient_ref=recipient_ref(prepared.recipient_email),
            correlation_ref=prepared.correlation_ref,
            actor_id=prepared.actor_id,
            outcome=None,
            created_at=now,
            updated_at=now,
        )
        self._inflight[key] = state
        try:
            existing = await self._store.find_active(key, within_seconds=self._dedup_window)
            if existing is not None:
                return existing
            if missing:
                failed = state.advance(
                    DeliveryStatus.FAILED, at=now, outcome="recipient unresolved"
                )
                await self._save(failed)
                raise EmailValidationError(missing)
            rendered = self._renderer.render(prepared)
            await self._save(state)
            return await self._deliver(state, rendered)
        finally:
            self._inflight.pop(key, None)

    async def _deliver(self, state: DeliveryState, rendered: RenderedMessage) -> DeliveryState:
        # The rendered message (which may carry a token) lives only in this frame.
        for attempt in range(1, self._max_attempts + 1):
            outcome = await self._attempt(rendered)
            if outcome.kind is OutcomeKind.SENT:
                state = await self._transition(state, DeliveryStatus.ACCEPTED, attempt, outcome)
                return await self._transition(state, DeliveryStatus.SENT, attempt, outcome)
            if outcome.kind is OutcomeKind.ACCEPTED:
                return await self._transition(state, DeliveryStatus.ACCEPTED, attempt, outcome)
            if outcome.kind is OutcomeKind.TERMINAL_FAILURE or attempt == self._max_attempts:
                return await self._transition(state, DeliveryStatus.FAILED, attempt, outcome)
            # Transient: stay Queued, same key, try again.
            state = await self._transition(state, DeliveryStatus.QUEUED, attempt, outcome)
        raise AssertionError("unreachable: the last attempt always ends in a terminal state")

    async def _attempt(self, rendered: RenderedMessage) -> SendOutcome:
        try:
            return await self._sender.send(rendered)
        except Exception as exc:  # a sender must not raise; treat it as transient
            return SendOutcome(OutcomeKind.TRANSIENT_FAILURE, f"sender raised {type(exc).__name__}")

    async def _transition(
        self, state: DeliveryState, status: DeliveryStatus, attempt: int, outcome: SendOutcome
    ) -> DeliveryState:
        summary = outcome.kind.value
        if outcome.detail:
            summary = f"{summary}: {outcome.detail}"
        new_state = state.advance(
            status, at=self._clock(), attempts=attempt, outcome=summary[:MAX_OUTCOME_LENGTH]
        )
        await self._save(new_state)
        return new_state

    async def _save(self, state: DeliveryState) -> None:
        """Persist a state change and emit its Delivery_Record."""
        await self._store.upsert(state)
        self._log_sink.emit(DeliveryRecord.from_state(state))
