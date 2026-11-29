"""Email_Sender_Implementation selection.

An owning service calls ``build_email_sender`` once at startup; the resulting
instance is the only sender for the process lifetime.

Known implementations:

- ``local``: ``LocalEmailSink`` (default; console log or local SMTP catcher).
- ``ses``: ``SesEmailSender`` (infra-baseline 2.1), with ``SES_SENDER_ADDRESS``,
  ``SES_CONFIGURATION_SET`` and ``CLOUD_REGION``; a missing one fails startup naming
  it. Imported only when selected, so the local setup never loads boto3.
  Templates, the interface and owning-service logic are the same for both.
"""

from ..errors import EmailSenderConfigError
from ..interface import EmailSender
from ..settings import EmailSettings
from .local import LocalEmailSink

KNOWN_SENDERS = ("local", "ses")

__all__ = ["KNOWN_SENDERS", "EmailSenderConfigError", "LocalEmailSink", "build_email_sender"]


def build_email_sender(settings: EmailSettings) -> EmailSender:
    name = settings.email_sender.strip().lower()
    if name == "local":
        return LocalEmailSink(
            mode=settings.email_local_sink_mode.strip().lower(),
            smtp_url=settings.email_local_smtp_url,
        )
    if not name:
        raise EmailSenderConfigError(
            f"EMAIL_SENDER is not set; expected one of: {', '.join(KNOWN_SENDERS)}"
        )
    if name == "ses":
        from .ses import SesEmailSender

        return SesEmailSender(
            sender_address=settings.ses_sender_address,
            configuration_set=settings.ses_configuration_set,
            region=settings.cloud_region,
        )
    raise EmailSenderConfigError(
        f"EMAIL_SENDER={settings.email_sender!r} is not a known email sender; "
        f"expected one of: {', '.join(KNOWN_SENDERS)}"
    )
