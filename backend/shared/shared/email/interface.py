"""The Email_Sender_Interface: the one narrow surface every sender implements.

A sender exposes a single ``send`` for one rendered transactional message. There
is deliberately no batch, bulk or marketing operation and nothing
provider-specific; retry and state decisions belong to the DeliveryEngine.
"""

import enum
from dataclasses import dataclass
from typing import Protocol

from .messages import RenderedMessage


class OutcomeKind(enum.StrEnum):
    # The provider took the message but has not yet confirmed handoff.
    ACCEPTED = "accepted"
    # Handoff for delivery is confirmed.
    SENT = "sent"
    # Worth another attempt (connection refused, throttled, timeout).
    TRANSIENT_FAILURE = "transient_failure"
    # Retrying cannot help (recipient rejected, message refused).
    TERMINAL_FAILURE = "terminal_failure"


@dataclass(frozen=True)
class SendOutcome:
    kind: OutcomeKind
    # Short technical summary for the Delivery_Record; never the message body.
    detail: str | None = None


class EmailSender(Protocol):
    name: str

    async def send(self, message: RenderedMessage) -> SendOutcome:
        """Hand one rendered transactional message to this implementation.

        Reports every delivery problem as a ``SendOutcome``; never raises for one.
        """
        ...
