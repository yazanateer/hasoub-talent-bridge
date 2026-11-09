"""EmailSender conformance: every implementation passes the same cases.

A sender either delivers an attachment intact or reports a failure; it never
drops one silently. Runs with no network: the local SMTP catcher is faked.
"""

import smtplib
from collections.abc import Callable
from email.message import EmailMessage
from typing import Any

import pytest

from shared.email.interface import EmailSender, OutcomeKind
from shared.email.messages import Attachment, RenderedMessage
from shared.email.senders.local import LocalEmailSink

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


SENDERS: dict[str, Callable[[], EmailSender]] = {
    "local-console": lambda: LocalEmailSink(mode="console"),
    "local-smtp": lambda: LocalEmailSink(mode="smtp"),
}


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

    if outcome.kind not in (OutcomeKind.SENT, OutcomeKind.ACCEPTED):
        assert outcome.kind in (OutcomeKind.TRANSIENT_FAILURE, OutcomeKind.TERMINAL_FAILURE)
        return
    if isinstance(sender, LocalEmailSink):
        [recorded] = sender.recorded
        assert recorded.message.attachments == (attachment,)
    if name == "local-smtp":
        [mime] = FakeSmtp.sent
        [part] = list(mime.iter_attachments())
        assert part.get_content_type() == "text/calendar"
        assert part.get_param("method") == "REQUEST"
        assert part.get_filename() == "meeting.ics"
        assert part.get_payload(decode=True) == ICS
