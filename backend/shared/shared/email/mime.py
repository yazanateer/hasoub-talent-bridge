"""The MIME message every sender hands over (transactional-email, infra-baseline 2.1).

One builder, so the local SMTP catcher and SES receive the same message: a
plain-text body, ``Content-Language``, and each attachment with its media type,
filename and parameters (``method=REQUEST`` for an invitation).
"""

from email.message import EmailMessage

from .messages import RenderedMessage


def build_mime(message: RenderedMessage, sender: str) -> EmailMessage:
    mime = EmailMessage()
    mime["From"] = sender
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
    return mime
