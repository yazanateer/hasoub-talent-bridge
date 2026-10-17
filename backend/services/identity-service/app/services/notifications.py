"""Delivery of verification and password-reset tokens.

Email delivery is owned by `transactional-email` (spec 3), which will provide an
implementation backed by its email-sender interface. Until then the local
implementation writes the token to the service log in dev only, so the flows
are usable end to end without any email infrastructure.
"""

import logging
from typing import Protocol

logger = logging.getLogger(__name__)


class TokenNotifier(Protocol):
    async def send_verification(self, *, email: str, token: str) -> None: ...

    async def send_password_reset(self, *, email: str, token: str) -> None: ...


class LoggingTokenNotifier:
    def __init__(self, *, reveal_tokens: bool) -> None:
        self._reveal = reveal_tokens

    async def send_verification(self, *, email: str, token: str) -> None:
        self._log("verification", email, token)

    async def send_password_reset(self, *, email: str, token: str) -> None:
        self._log("password-reset", email, token)

    def _log(self, kind: str, email: str, token: str) -> None:
        if self._reveal:
            logger.info("%s token for %s: %s", kind, email, token)
        else:
            logger.info("%s token issued for %s (delivery pending spec 3)", kind, email)
