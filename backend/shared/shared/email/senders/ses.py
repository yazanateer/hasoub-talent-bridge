"""SesEmailSender: reserved slot for the cloud Email_Sender_Implementation.

Not implemented in this spec, and ``build_email_sender`` refuses ``ses`` until
it is. ``infra-baseline`` (spec 12) fills it in:

- deliver one ``RenderedMessage`` through Amazon SES (boto3, imported only in
  this module), with the sender address and region from environment variables
  documented in each owning service's ``.env.example``;
- map SES responses onto ``SendOutcome``: accepted -> ``SENT``, throttling or
  5xx -> ``TRANSIENT_FAILURE``, rejected message or address -> ``TERMINAL_FAILURE``;
- never raise for a delivery problem and never log the message body;
- carry ``RenderedMessage.attachments`` (one-on-one-scheduling): map them to a
  raw MIME send (``SendRawEmail``) with each attachment's media type, filename
  and parameters (e.g. ``method=REQUEST`` for ``text/calendar``), or return
  ``TERMINAL_FAILURE``; never drop an attachment silently;
- pass the same ``EmailSender`` conformance suite as ``LocalEmailSink``;
- add ``ses`` to ``KNOWN_SENDERS`` and a branch in ``build_email_sender``.
"""

from ..errors import EmailSenderConfigError
from ..interface import SendOutcome
from ..messages import RenderedMessage


class SesEmailSender:
    name = "ses"

    def __init__(self) -> None:
        raise EmailSenderConfigError("SesEmailSender is built by infra-baseline (spec 12)")

    async def send(self, message: RenderedMessage) -> SendOutcome:
        raise NotImplementedError
