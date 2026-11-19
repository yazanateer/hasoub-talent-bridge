"""Thread notifications through the shared Email_Capability (threads Requirement 16).

Every email goes through the Email_Sender_Interface via the DeliveryEngine, never
a provider directly (16.1). The recipient's address and Recipient_Locale are
fetched from identity-service for this one email and never stored (19.7). The
Template carries the localized Author_Label, so a Referrer only ever reads "HL"
and never an individual admin (16.5). The Thread_Subject goes into the body as
plain text with control characters neutralised (16.10); the Delivery_Record holds
only the template id, a recipient digest and a correlation id, never the subject
or the rendered body (16.12).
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
    "Referrer": "thread_message_from_referrer",
}
DIGEST_TEMPLATE = "thread_digest"


def plain_subject(subject: str) -> str:
    """Control and format characters become spaces, so the subject can create no
    header, line break or bidi trick in the email; everything else is kept."""
    return "".join(" " if unicodedata.category(ch) in ("Cc", "Cf") else ch for ch in subject)


class EmailThreadNotifier:
    def __init__(self, *, engine: DeliveryEngine, identity: IdentityContactClient) -> None:
        self._engine = engine
        self._identity = identity

    async def send(self, email: ThreadEmail) -> None:
        try:
            contact = await self._identity.get_contact(email.recipient_account_id)
        except AccountNotFoundError:
            # No Active account: send nothing and record no Send_Attempt (14.13).
            logger.info("thread notification skipped: recipient has no active account")
            return
        except IdentityUnavailableError:
            # Unresolvable: the engine records a terminal Failed with no attempt (14.9).
            contact = None
        if email.kind is EmailKind.IMMEDIATE:
            template = IMMEDIATE_TEMPLATES[email.author_label or ""]
            data = {"thread_subject": plain_subject(email.subject), "thread_link": email.link}
        else:
            template = DIGEST_TEMPLATE
            data = {
                "thread_subject": plain_subject(email.subject),
                "thread_link": email.link,
                "message_count": str(email.message_count or 0),
            }
        prepared = PreparedMessage(
            recipient_email=contact.email if contact and contact.email else None,
            template_id=template,
            data=data,
            locale=contact.locale if contact else None,
            idempotency_key=email.idempotency_key,
            correlation_ref=f"rthread:{email.thread_id}",
        )
        try:
            await self._engine.submit(prepared)
        except EmailCapabilityError as exc:
            logger.warning("thread notification not sent: %s", type(exc).__name__)
        except Exception:
            logger.exception("thread notification failed")
