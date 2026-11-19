"""Candidate_Thread notifications through the shared Email_Capability (threads 16).

Every email goes through the Email_Sender_Interface via the service's
DeliveryEngine, never a provider directly (16.1). The recipient's address and
Recipient_Locale come from identity-service's internal contact contract for this
email only (14.7). The Template carries the localized Author_Label, so a
Candidate reads "HL" and never an individual admin (16.5). The Thread_Subject
goes into the body as plain text with control and format characters neutralised
(16.10); the Delivery_Record keeps only the template id, a recipient digest and
a correlation id, never the subject or the rendered body (16.12).
"""

import logging
import unicodedata

from shared.email.engine import DeliveryEngine
from shared.email.errors import EmailCapabilityError
from shared.email.messages import PreparedMessage

from app.clients.identity import (
    AccountNotFoundError,
    IdentityContactClient,
    IdentityUnavailableError,
)
from app.services.thread_notifications import EmailKind, ThreadEmail

logger = logging.getLogger(__name__)

IMMEDIATE_TEMPLATES = {
    "HL": "thread_message_from_hl",
    "Candidate": "thread_message_from_candidate",
}
DIGEST_TEMPLATE = "thread_digest"


def plain_subject(subject: str) -> str:
    """Control and format characters become spaces; everything else is kept."""
    return "".join(" " if unicodedata.category(ch) in ("Cc", "Cf") else ch for ch in subject)


class EmailThreadNotifier:
    def __init__(self, *, engine: DeliveryEngine, identity: IdentityContactClient) -> None:
        self._engine = engine
        self._identity = identity

    async def send(self, email: ThreadEmail) -> None:
        try:
            contact = await self._identity.get_contact(email.recipient_account_id)
        except AccountNotFoundError:
            # No Active account: nothing is sent and no Send_Attempt is recorded (14.13).
            logger.info("thread notification skipped: recipient has no active account")
            return
        except IdentityUnavailableError:
            # Unresolvable: the engine records a terminal Failed with no attempt (14.9).
            contact = None
        data = {"thread_subject": plain_subject(email.subject), "thread_link": email.link}
        if email.kind is EmailKind.IMMEDIATE:
            template = IMMEDIATE_TEMPLATES[email.author_label or ""]
        else:
            template = DIGEST_TEMPLATE
            data["message_count"] = str(email.message_count or 0)
        prepared = PreparedMessage(
            recipient_email=contact.email if contact and contact.email else None,
            template_id=template,
            data=data,
            locale=contact.locale if contact else None,
            idempotency_key=email.idempotency_key,
            correlation_ref=f"cthread:{email.thread_id}",
        )
        try:
            await self._engine.submit(prepared)
        except EmailCapabilityError as exc:
            logger.warning("thread notification not sent: %s", type(exc).__name__)
        except Exception:
            logger.exception("thread notification failed")
