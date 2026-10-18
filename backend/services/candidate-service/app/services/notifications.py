"""Candidate notifications.

Delivery is owned by `transactional-email` (spec 3), which will provide an
implementation behind this interface. Until then the local implementation logs
the intent, so the decline flow works end to end without email infrastructure.
"""

import logging
from typing import Protocol

from app.core.config import Settings

logger = logging.getLogger(__name__)


class Notifier(Protocol):
    async def notify_decline(self, *, account_id: str, message: str) -> None: ...


class LoggingNotifier:
    async def notify_decline(self, *, account_id: str, message: str) -> None:
        logger.info(
            "decline notification for account %s (%d-character message; delivery pending spec 3)",
            account_id,
            len(message),
        )


def build_notifier(settings: Settings) -> Notifier:
    """Select the implementation named by NOTIFIER; an unknown value fails startup."""
    if settings.notifier == "logging":
        return LoggingNotifier()
    raise ValueError(f"Unknown NOTIFIER {settings.notifier!r}; supported: 'logging'")
