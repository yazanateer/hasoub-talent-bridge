"""Referrer approval-decision Notification (referrers-and-jobs 4.7, 4.8).

Two implementations of ``ReferrerNotifier``, selected by the existing
TOKEN_NOTIFIER setting:

- ``LoggingReferrerNotifier`` logs the intent and the message length only.
- ``EmailReferrerNotifier`` sends ``referrer_approved`` / ``referrer_declined``
  through the shared Email_Capability in the Referrer's preferred locale.

Both run after the decision committed; ReferrerService also catches anything
they raise, so a delivery failure never undoes the decision.
"""

import logging
import uuid
from typing import Protocol

from shared.email.engine import DeliveryEngine
from shared.email.errors import EmailCapabilityError
from shared.email.messages import PreparedMessage
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.account import Account
from app.models.enums import ApprovalState

logger = logging.getLogger(__name__)


class ReferrerNotifier(Protocol):
    async def notify_decision(
        self, *, account_id: uuid.UUID, state: ApprovalState, decline_message: str | None
    ) -> None: ...


class LoggingReferrerNotifier:
    async def notify_decision(
        self, *, account_id: uuid.UUID, state: ApprovalState, decline_message: str | None
    ) -> None:
        logger.info(
            "referrer decision %s for account %s (%d-character message)",
            state.value,
            account_id,
            len(decline_message or ""),
        )


class EmailReferrerNotifier:
    """Addresses the Account's own email; the account is owned here, so no HTTP lookup."""

    def __init__(
        self,
        engine: DeliveryEngine,
        sessionmaker: async_sessionmaker[AsyncSession],
        *,
        link_base_url: str,
    ) -> None:
        self._engine = engine
        self._sessionmaker = sessionmaker
        self._base = link_base_url.rstrip("/")

    async def notify_decision(
        self, *, account_id: uuid.UUID, state: ApprovalState, decline_message: str | None
    ) -> None:
        async with self._sessionmaker() as db:
            account = await db.get(Account, account_id)
        if state is ApprovalState.APPROVED:
            template_id = "referrer_approved"
            data = {"jobs_url": f"{self._base}/referrer/jobs"}
        elif state is ApprovalState.DECLINED:
            template_id = "referrer_declined"
            data = {"decline_message": decline_message or ""}
        else:
            return
        prepared = PreparedMessage(
            recipient_email=account.email if account else None,
            template_id=template_id,
            data=data,
            locale=account.preferred_locale if account else None,
            idempotency_key=f"referrer-decision:{account_id}",
            correlation_ref=f"referrer-decision:{account_id}",
        )
        try:
            await self._engine.submit(prepared)
        except EmailCapabilityError as exc:
            logger.warning("referrer decision email for account %s not sent: %s", account_id, exc)
