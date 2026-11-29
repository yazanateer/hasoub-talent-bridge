"""A transport that keeps error events in memory, for tests (infra-baseline 1.3)."""

from typing import Any

import sentry_sdk
from sentry_sdk.envelope import Envelope
from sentry_sdk.transport import Transport


class CapturingTransport(Transport):
    """Receives what the SDK would send; ``events`` holds each error event's payload."""

    def __init__(self) -> None:
        super().__init__()
        self.events: list[dict[str, Any]] = []

    def capture_envelope(self, envelope: Envelope) -> None:
        for item in envelope.items:
            if item.type == "event":
                payload = item.payload.json
                if isinstance(payload, dict):
                    self.events.append(payload)

    def flush(self, timeout: float, callback: Any = None) -> None:
        return None

    def kill(self) -> None:
        return None


def reset_error_tracking() -> None:
    """Close the active client and leave none, without reading SENTRY_DSN again."""
    sentry_sdk.get_client().close()
    sentry_sdk.get_global_scope().set_client(None)
