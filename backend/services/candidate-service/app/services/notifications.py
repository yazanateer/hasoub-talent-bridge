"""Candidate notifications.

Two implementations of ``Notifier``, selected by NOTIFIER:

- ``LoggingNotifier`` logs the intent only, so the decline flow works end to end
  without email infrastructure.
- ``EmailDeclineNotifier`` sends the decline message, and the erasure-completed
  notice, through the shared Email_Capability (transactional-email).

Neither ever logs a recipient address.
"""

import hashlib
import logging
from collections.abc import Callable
from typing import Protocol

from shared.email.engine import DeliveryEngine
from shared.email.errors import EmailCapabilityError
from shared.email.messages import PreparedMessage

from app.clients.identity import IdentityClient, IdentityRecipientResolver, RecipientResolver
from app.core.config import Settings

logger = logging.getLogger(__name__)


class Notifier(Protocol):
    async def notify_decline(self, *, account_id: str, message: str) -> None: ...

    async def notify_erasure_completed(
        self, *, contact_email: str, locale: str | None, deletion_request_id: str
    ) -> None:
        """Tell the Candidate their data was erased (candidate-file-and-admin-notes 13.13).

        ``contact_email`` was captured before erasure and is held only in memory.
        """
        ...


class LoggingNotifier:
    async def notify_decline(self, *, account_id: str, message: str) -> None:
        logger.info(
            "decline notification for account %s (%d-character message; delivery pending spec 3)",
            account_id,
            len(message),
        )

    async def notify_erasure_completed(
        self, *, contact_email: str, locale: str | None, deletion_request_id: str
    ) -> None:
        logger.info(
            "erasure-completed notification for deletion request %s (delivery pending spec 3)",
            deletion_request_id,
        )


class EmailDeclineNotifier:
    """Emails the candidate the Decline_Message, and nothing else.

    Runs after the decline committed. An unresolved address is recorded by the
    engine as a terminal ``Failed`` with no send attempt; that and any other
    email-path failure is logged here and never reaches the committed decline.
    """

    def __init__(self, engine: DeliveryEngine, recipients: RecipientResolver) -> None:
        self._engine = engine
        self._recipients = recipients

    async def notify_decline(self, *, account_id: str, message: str) -> None:
        recipient = await self._recipients.resolve(account_id)
        message_digest = hashlib.sha256(message.encode("utf-8")).hexdigest()
        prepared = PreparedMessage(
            recipient_email=recipient.email if recipient else None,
            template_id="candidate_decline",
            # Only the candidate-visible Decline_Message; no Internal_Content (5.2, 5.3).
            data={"decline_message": message},
            locale=recipient.locale if recipient else None,
            idempotency_key=f"decline:{account_id}:{message_digest}",
            correlation_ref=f"decline:{account_id}",
        )
        try:
            await self._engine.submit(prepared)
        except EmailCapabilityError as exc:
            logger.warning("decline email for account %s not sent: %s", account_id, exc)

    async def notify_erasure_completed(
        self, *, contact_email: str, locale: str | None, deletion_request_id: str
    ) -> None:
        prepared = PreparedMessage(
            recipient_email=contact_email,
            template_id="candidate_erasure_completed",
            # The template carries no personal data and needs none.
            data={},
            locale=locale,
            idempotency_key=f"erasure:{deletion_request_id}",
            correlation_ref=f"erasure:{deletion_request_id}",
        )
        try:
            await self._engine.submit(prepared)
        except EmailCapabilityError as exc:
            logger.warning(
                "erasure email for deletion request %s not sent: %s", deletion_request_id, exc
            )


# Builds the request's Notifier from the identity client and the caller's bearer
# credentials: the email notifier resolves the recipient as the acting admin.
NotifierFactory = Callable[[IdentityClient, str], Notifier]


def build_notifier(settings: Settings, *, email_engine: DeliveryEngine) -> NotifierFactory:
    """Select the implementation named by NOTIFIER; an unknown value fails startup."""
    if settings.notifier == "logging":
        logging_notifier = LoggingNotifier()
        return lambda _identity, _credentials: logging_notifier
    if settings.notifier == "email":
        return lambda identity, credentials: EmailDeclineNotifier(
            email_engine, IdentityRecipientResolver(identity, credentials)
        )
    raise ValueError(f"Unknown NOTIFIER {settings.notifier!r}; supported: 'logging', 'email'")
