"""EmailSender conformance: every implementation passes the same cases.

A sender either delivers an attachment intact or reports a failure; it never
drops one silently. Runs with no network: the local SMTP catcher is faked.
"""

import smtplib
from collections.abc import Callable, Iterator
from email import message_from_bytes, policy
from email.message import EmailMessage
from typing import Any

import boto3
import pytest
from moto import mock_aws
from moto.core.models import DEFAULT_ACCOUNT_ID
from moto.ses.models import ses_backends

from shared.email.interface import EmailSender, OutcomeKind
from shared.email.messages import Attachment, RenderedMessage
from shared.email.senders.local import LocalEmailSink
from shared.email.senders.ses import SesEmailSender

ICS = "BEGIN:VCALENDAR\r\nSUMMARY:اجتماع\r\nEND:VCALENDAR\r\n".encode()


class FakeSmtp:
    sent: list[EmailMessage] = []

    def __init__(self, *_: Any, **__: Any) -> None: ...

    def __enter__(self) -> "FakeSmtp":
        return self

    def __exit__(self, *_: Any) -> None: ...

    def send_message(self, message: EmailMessage) -> None:
        FakeSmtp.sent.append(message)


def message(*attachments: Attachment) -> RenderedMessage:
    return RenderedMessage(
        recipient_email="user@example.com",
        subject="Subject",
        body="Body",
        locale="en",
        direction="ltr",
        idempotency_key="k",
        correlation_ref="ref",
        attachments=attachments,
    )


REGION = "eu-central-1"
SES_SENDER = "no-reply@example.org"

SENDERS: dict[str, Callable[[], EmailSender]] = {
    "local-console": lambda: LocalEmailSink(mode="console"),
    "local-smtp": lambda: LocalEmailSink(mode="smtp"),
    # infra-baseline 2.1: the same cases against SES, mocked by moto.
    "ses": lambda: SesEmailSender(
        sender_address=SES_SENDER, configuration_set="hasoub-test", region=REGION
    ),
}


@pytest.fixture(autouse=True)
def fake_ses() -> Iterator[None]:
    with mock_aws():
        client = boto3.client("sesv2", region_name=REGION)
        client.create_email_identity(EmailIdentity=SES_SENDER)
        client.create_configuration_set(ConfigurationSetName="hasoub-test")
        yield


def ses_raw_messages() -> list[EmailMessage]:
    """The raw messages moto's SES received, parsed."""
    parsed: list[EmailMessage] = []
    for sent in ses_backends[DEFAULT_ACCOUNT_ID][REGION].sent_messages:
        raw = sent.raw_data
        data = raw.encode() if isinstance(raw, str) else raw
        mime = message_from_bytes(data, policy=policy.default)
        assert isinstance(mime, EmailMessage)
        parsed.append(mime)
    return parsed


@pytest.fixture(autouse=True)
def fake_smtp(monkeypatch: pytest.MonkeyPatch) -> None:
    FakeSmtp.sent = []
    monkeypatch.setattr(smtplib, "SMTP", FakeSmtp)


@pytest.mark.parametrize("name", list(SENDERS))
async def test_plain_message_is_sent(name: str) -> None:
    outcome = await SENDERS[name]().send(message())
    assert outcome.kind is OutcomeKind.SENT


@pytest.mark.parametrize("name", list(SENDERS))
async def test_attachment_is_delivered_intact_or_reported(name: str) -> None:
    sender = SENDERS[name]()
    attachment = Attachment(
        filename="meeting.ics",
        media_type="text/calendar",
        content=ICS,
        parameters={"method": "REQUEST", "charset": "utf-8"},
    )

    outcome = await sender.send(message(attachment))

    if name == "ses":
        # SES must carry the attachment, not report a failure (infra-baseline 2.1).
        assert outcome.kind is OutcomeKind.SENT, outcome
    if outcome.kind not in (OutcomeKind.SENT, OutcomeKind.ACCEPTED):
        assert outcome.kind in (OutcomeKind.TRANSIENT_FAILURE, OutcomeKind.TERMINAL_FAILURE)
        return
    if isinstance(sender, LocalEmailSink):
        [recorded] = sender.recorded
        assert recorded.message.attachments == (attachment,)
    if name in ("local-smtp", "ses"):
        [mime] = FakeSmtp.sent if name == "local-smtp" else ses_raw_messages()
        [part] = list(mime.iter_attachments())
        assert part.get_content_type() == "text/calendar"
        assert part.get_param("method") == "REQUEST"
        assert part.get_filename() == "meeting.ics"
        assert part.get_payload(decode=True) == ICS
