"""LocalEmailSink: the development Email_Sender_Implementation.

It never contacts AWS and never sends real email. Every message is recorded
in-process for inspection, and then either written to the service log
(``console``, the dev reveal path) or handed to a local SMTP catcher such as
Mailpit (``smtp``) with the standard library's ``smtplib``.
"""

import asyncio
import logging
import smtplib
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from email.message import EmailMessage
from urllib.parse import urlsplit

from ..errors import EmailSenderConfigError
from ..interface import OutcomeKind, SendOutcome
from ..messages import RenderedMessage
from ..store import utc_now

logger = logging.getLogger(__name__)

SINK_MODES = ("console", "smtp")
DEFAULT_SMTP_PORT = 1025
# Envelope sender for the local catcher only; the SES slot configures its own.
LOCAL_FROM_ADDRESS = "no-reply@hasoub.local"


@dataclass(frozen=True)
class RecordedEmail:
    # The whole message, attachments included (media type, parameters such as
    # the calendar `method`, and full bytes), so it is inspectable locally.
    message: RenderedMessage
    outcome: SendOutcome
    recorded_at: datetime


class LocalEmailSink:
    name = "local"

    def __init__(
        self,
        *,
        mode: str = "console",
        smtp_url: str = f"smtp://localhost:{DEFAULT_SMTP_PORT}",
        max_recorded: int = 1000,
    ) -> None:
        if mode not in SINK_MODES:
            raise EmailSenderConfigError(
                f"EMAIL_LOCAL_SINK_MODE={mode!r} is not known; expected one of: "
                f"{', '.join(SINK_MODES)}"
            )
        parsed = urlsplit(smtp_url)
        if mode == "smtp" and (parsed.scheme != "smtp" or not parsed.hostname):
            raise EmailSenderConfigError(
                f"EMAIL_LOCAL_SMTP_URL={smtp_url!r} must look like smtp://host:port"
            )
        self._mode = mode
        self._smtp_host = parsed.hostname or "localhost"
        self._smtp_port = parsed.port or DEFAULT_SMTP_PORT
        self._recorded: deque[RecordedEmail] = deque(maxlen=max_recorded)

    @property
    def recorded(self) -> tuple[RecordedEmail, ...]:
        return tuple(self._recorded)

    def clear(self) -> None:
        self._recorded.clear()

    async def send(self, message: RenderedMessage) -> SendOutcome:
        if self._mode == "console":
            logger.info(
                "local email to %s (%s, %s)\nSubject: %s\n\n%s",
                message.recipient_email,
                message.locale,
                message.direction,
                message.subject,
                message.body,
            )
            for attachment in message.attachments:
                # Never the bytes; the full content is in ``recorded``.
                logger.info(
                    "  attachment %s (%s, method=%s, %d bytes)",
                    attachment.filename,
                    attachment.media_type,
                    attachment.parameters.get("method", "-"),
                    len(attachment.content),
                )
            outcome = SendOutcome(OutcomeKind.SENT, "recorded by local console sink")
        else:
            outcome = await asyncio.to_thread(self._send_smtp, message)
        self._recorded.append(RecordedEmail(message, outcome, utc_now()))
        return outcome

    def _send_smtp(self, message: RenderedMessage) -> SendOutcome:
        mime = EmailMessage()
        mime["From"] = LOCAL_FROM_ADDRESS
        mime["To"] = message.recipient_email
        mime["Subject"] = message.subject
        mime.set_content(message.body)
        # After set_content, which clears every Content-* header it finds.
        mime["Content-Language"] = message.locale
        for attachment in message.attachments:
            maintype, _, subtype = attachment.media_type.partition("/")
            mime.add_attachment(
                attachment.content,
                maintype=maintype,
                subtype=subtype,
                filename=attachment.filename,
                params=dict(attachment.parameters),
            )
        try:
            with smtplib.SMTP(self._smtp_host, self._smtp_port, timeout=10) as smtp:
                smtp.send_message(mime)
        except smtplib.SMTPRecipientsRefused:
            return SendOutcome(OutcomeKind.TERMINAL_FAILURE, "local SMTP sink refused recipient")
        except (smtplib.SMTPException, OSError) as exc:
            return SendOutcome(
                OutcomeKind.TRANSIENT_FAILURE, f"local SMTP sink: {type(exc).__name__}"
            )
        return SendOutcome(OutcomeKind.SENT, "handed to local SMTP sink")
