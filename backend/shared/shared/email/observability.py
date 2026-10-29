"""Delivery_Records and the logging-sink seam they go through.

A DeliveryRecord is built only from a DeliveryState, which has no field for a
token, an address or message content, so no record can carry one: no plaintext
token, no body (whatever the active sender) and no Internal_Content. Records go
to the standard ``logging`` hierarchy, the Platform's local logging sink in
phase 2; ``infra-baseline`` attaches the CloudWatch / Sentry handlers to it
without changing these calls. Only ``LocalEmailSink`` in console mode, the dev
reveal path, ever logs a message body.
"""

import logging
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, Protocol

from .store import DeliveryState

DELIVERY_LOGGER_NAME = "shared.email.delivery"


@dataclass(frozen=True)
class DeliveryRecord:
    idempotency_key: str  # digest
    template_id: str
    status: str
    attempts: int
    outcome: str | None
    correlation_ref: str
    recipient_ref: str
    actor_id: str | None
    recorded_at: datetime

    @classmethod
    def from_state(cls, state: DeliveryState) -> "DeliveryRecord":
        return cls(
            idempotency_key=state.idempotency_key,
            template_id=state.template_id,
            status=state.status.value,
            attempts=state.attempts,
            outcome=state.outcome,
            correlation_ref=state.correlation_ref,
            recipient_ref=state.recipient_ref,
            actor_id=state.actor_id,
            recorded_at=state.updated_at,
        )

    def as_log_fields(self) -> dict[str, Any]:
        fields = asdict(self)
        fields["recorded_at"] = self.recorded_at.isoformat()
        return fields


class DeliveryLogSink(Protocol):
    def emit(self, record: DeliveryRecord) -> None: ...


class LoggingDeliveryLogSink:
    def __init__(self, logger: logging.Logger | None = None) -> None:
        self._logger = logger or logging.getLogger(DELIVERY_LOGGER_NAME)

    def emit(self, record: DeliveryRecord) -> None:
        level = logging.WARNING if record.status == "Failed" else logging.INFO
        self._logger.log(
            level,
            "email delivery %s: template=%s status=%s attempts=%d outcome=%s actor=%s at=%s",
            record.correlation_ref,
            record.template_id,
            record.status,
            record.attempts,
            record.outcome,
            record.actor_id,
            record.recorded_at.isoformat(),
            extra={"delivery_record": record.as_log_fields()},
        )
