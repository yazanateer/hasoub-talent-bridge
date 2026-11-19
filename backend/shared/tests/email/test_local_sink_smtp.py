"""LocalEmailSink in ``smtp`` mode keeps the language header (threads 16.9)."""

from email.message import EmailMessage
from typing import Any

import pytest

from shared.email.messages import RenderedMessage
from shared.email.senders.local import LocalEmailSink


class FakeSmtp:
    sent: list[EmailMessage] = []

    def __init__(self, *_: Any, **__: Any) -> None:
        pass

    def __enter__(self) -> "FakeSmtp":
        return self

    def __exit__(self, *_: Any) -> None:
        return None

    def send_message(self, message: EmailMessage) -> None:
        FakeSmtp.sent.append(message)


async def test_smtp_mode_carries_content_language(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("shared.email.senders.local.smtplib.SMTP", FakeSmtp)
    FakeSmtp.sent = []
    sink = LocalEmailSink(mode="smtp", smtp_url="smtp://127.0.0.1:1025")
    await sink.send(
        RenderedMessage(
            recipient_email="r@example.com",
            subject="Subject",
            body="שלום",
            locale="he",
            direction="rtl",
            idempotency_key="k",
            correlation_ref="c",
        )
    )
    (message,) = FakeSmtp.sent
    assert message["Content-Language"] == "he"
    assert message.get_content().strip() == "שלום"
