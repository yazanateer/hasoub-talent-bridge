"""Delivery of verification and password-reset tokens, and the Google sign-in notice.

Two implementations of ``TokenNotifier``, selected by TOKEN_NOTIFIER:

- ``LoggingTokenNotifier`` writes the token to the service log in dev only, so
  the flows work end to end without any email infrastructure.
- ``EmailTokenNotifier`` sends it through the shared Email_Capability
  (transactional-email).

Both also send the "Google sign-in was added" notice (google-sign-in 2.5) through
``send_sign_in_method_added``; neither ever writes the address to a log line for
it (5.7).
"""

import hashlib
import logging
from datetime import datetime
from typing import Protocol
from zoneinfo import ZoneInfo

from shared.email.engine import DeliveryEngine
from shared.email.messages import PreparedMessage

logger = logging.getLogger(__name__)

# The notice states the time the way HasoubLabs and its users read it.
NOTICE_TZ = ZoneInfo("Asia/Jerusalem")


def notice_time(moment: datetime) -> str:
    return moment.astimezone(NOTICE_TZ).strftime("%Y-%m-%d %H:%M")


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

    async def send_sign_in_method_added(self, *, email: str, added_at: datetime) -> None:
        logger.info(
            "google sign-in notice at %s (delivery needs TOKEN_NOTIFIER=email)",
            notice_time(added_at),
        )

    def _log(self, kind: str, email: str, token: str) -> None:
        if self._reveal:
            logger.info("%s token for %s: %s", kind, email, token)
        else:
            logger.info("%s token issued for %s (delivery pending spec 3)", kind, email)


def _token_ref(token: str) -> str:
    """Correlates a send with its token without putting any of the token in records."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()[:12]


class EmailTokenNotifier:
    """Sends exactly the token identity issued; never checks whether the address has an account.

    The caller has already committed. Every failure is logged (without the token)
    and swallowed, so the response, and with it the password-reset
    non-disclosure, never depends on email delivery.
    """

    def __init__(self, engine: DeliveryEngine, *, link_base_url: str) -> None:
        self._engine = engine
        self._base = link_base_url.rstrip("/")

    async def send_verification(self, *, email: str, token: str) -> None:
        # A resend carries a newly issued token, so it gets its own key (3.4).
        await self._submit(
            PreparedMessage(
                recipient_email=email,
                template_id="verification",
                data={"verify_url": f"{self._base}/verify-email?token={token}"},
                locale=None,
                idempotency_key=f"verify:{email}:{token}",
                correlation_ref=f"verify:{_token_ref(token)}",
            )
        )

    async def send_password_reset(self, *, email: str, token: str) -> None:
        await self._submit(
            PreparedMessage(
                recipient_email=email,
                template_id="password_reset",
                data={"reset_url": f"{self._base}/reset-password?token={token}"},
                locale=None,
                idempotency_key=f"reset:{token}",
                correlation_ref=f"reset:{_token_ref(token)}",
            )
        )

    async def send_sign_in_method_added(self, *, email: str, added_at: datetime) -> None:
        key = f"google-linked:{email.lower()}:{added_at.isoformat()}"
        await self._submit(
            PreparedMessage(
                recipient_email=email,
                template_id="sign_in_method_added",
                data={
                    "added_at": notice_time(added_at),
                    "reset_url": f"{self._base}/forgot-password",
                },
                locale=None,
                # One notice per link, however often a send is retried.
                idempotency_key=key,
                correlation_ref=f"google-linked:{_token_ref(key)}",
            )
        )

    async def _submit(self, prepared: PreparedMessage) -> None:
        try:
            await self._engine.submit(prepared)
        except Exception:
            logger.exception("email delivery failed for %s", prepared.correlation_ref)
