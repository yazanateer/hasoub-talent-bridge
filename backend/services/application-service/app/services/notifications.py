"""The nudge email to a Candidate who went quiet after Submitted (8.1, 8.8).

Two implementations of ``NudgeNotifier``, selected by NOTIFIER:

- ``LoggingNudgeNotifier`` logs the intent only, so the sweep works end to end
  without email infrastructure.
- ``EmailNudgeNotifier`` sends the ``application_nudge`` template through the
  shared Email_Capability (transactional-email) in the recipient's locale.

Neither ever logs a recipient address (NFR 2.3): only the application id and cycle.
"""

import logging
import uuid
from dataclasses import dataclass
from typing import Protocol

from shared.email.engine import DeliveryEngine
from shared.email.errors import EmailCapabilityError
from shared.email.messages import PreparedMessage
from shared.email.store import DeliveryStatus, utc_now

from app.clients.identity import Recipient
from app.core.config import KNOWN_NOTIFIERS, ApplicationServiceConfigError, Settings

logger = logging.getLogger(__name__)

TEMPLATE_ID = "application_nudge"
APPLICATIONS_PATH = "/candidate/applications"


@dataclass(frozen=True)
class NudgeOutcome:
    # The message was accepted for delivery: record the nudge as sent.
    sent: bool
    # False when no send was attempted now: the engine returned an earlier failed
    # delivery still inside its dedup window, which is not a new failed attempt.
    attempted: bool = True


def nudge_key(application_id: uuid.UUID, cycle: int) -> str:
    """One nudge per Nudge_Cycle (8.4, 8.11)."""
    return f"application-nudge:{application_id}:{cycle}"


class NudgeNotifier(Protocol):
    async def send_nudge(
        self,
        *,
        application_id: uuid.UUID,
        cycle: int,
        recipient: Recipient,
        job_title: str,
        company_name: str,
    ) -> NudgeOutcome: ...


class LoggingNudgeNotifier:
    async def send_nudge(
        self,
        *,
        application_id: uuid.UUID,
        cycle: int,
        recipient: Recipient,
        job_title: str,
        company_name: str,
    ) -> NudgeOutcome:
        logger.info("nudge for application %s, cycle %d (NOTIFIER=logging)", application_id, cycle)
        return NudgeOutcome(sent=True)


class EmailNudgeNotifier:
    def __init__(self, engine: DeliveryEngine, *, link_base_url: str) -> None:
        self._engine = engine
        self._applications_url = f"{link_base_url.rstrip('/')}{APPLICATIONS_PATH}"

    async def send_nudge(
        self,
        *,
        application_id: uuid.UUID,
        cycle: int,
        recipient: Recipient,
        job_title: str,
        company_name: str,
    ) -> NudgeOutcome:
        key = nudge_key(application_id, cycle)
        prepared = PreparedMessage(
            recipient_email=recipient.email,
            template_id=TEMPLATE_ID,
            # Job title, company and the link only: no score, no assessment.
            data={
                "job_title": job_title,
                "company_name": company_name,
                "applications_url": self._applications_url,
            },
            locale=recipient.locale,
            idempotency_key=key,
            correlation_ref=key,
        )
        started = utc_now()
        try:
            state = await self._engine.submit(prepared)
        except EmailCapabilityError as exc:
            logger.warning(
                "nudge email for application %s, cycle %d not sent: %s",
                application_id,
                cycle,
                type(exc).__name__,
            )
            return NudgeOutcome(sent=False)
        if state.status in (DeliveryStatus.ACCEPTED, DeliveryStatus.SENT):
            return NudgeOutcome(sent=True)
        logger.warning(
            "nudge email for application %s, cycle %d ended as %s",
            application_id,
            cycle,
            state.status.value,
        )
        return NudgeOutcome(sent=False, attempted=state.updated_at >= started)


def build_notifier(settings: Settings, *, email_engine: DeliveryEngine) -> NudgeNotifier:
    """Select the implementation named by NOTIFIER; an unknown value fails startup."""
    name = settings.notifier.strip().lower()
    if name == "logging":
        return LoggingNudgeNotifier()
    if name == "email":
        return EmailNudgeNotifier(email_engine, link_base_url=settings.email_link_base_url)
    raise ApplicationServiceConfigError(
        f"NOTIFIER={settings.notifier!r} is not known; "
        f"expected one of: {', '.join(KNOWN_NOTIFIERS)}"
    )
