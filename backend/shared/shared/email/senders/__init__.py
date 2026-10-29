"""Email_Sender_Implementation selection.

An owning service calls ``build_email_sender`` once at startup; the resulting
instance is the only sender for the process lifetime.

Known implementations:

- ``local``: ``LocalEmailSink`` (default; console log or local SMTP catcher).
- ``ses``: reserved slot for ``SesEmailSender`` in ``senders/ses.py``, built by
  ``infra-baseline`` (spec 12). Selecting it before then fails at startup.
  Enabling it is a configuration change: ``EMAIL_SENDER=ses`` plus its own
  settings; templates, the interface and owning-service logic stay unchanged.
"""

from ..errors import EmailSenderConfigError
from ..interface import EmailSender
from ..settings import EmailSettings
from .local import LocalEmailSink

KNOWN_SENDERS = ("local",)
RESERVED_SENDERS = ("ses",)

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
    if name in RESERVED_SENDERS:
        raise EmailSenderConfigError(
            f"EMAIL_SENDER={settings.email_sender!r} is reserved for infra-baseline (spec 12) "
            f"and not built yet; expected one of: {', '.join(KNOWN_SENDERS)}"
        )
    raise EmailSenderConfigError(
        f"EMAIL_SENDER={settings.email_sender!r} is not a known email sender; "
        f"expected one of: {', '.join(KNOWN_SENDERS)}"
    )
