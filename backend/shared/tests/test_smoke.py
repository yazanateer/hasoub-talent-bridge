"""Smoke checks for the shared Email_Capability, run with no network and no AWS."""

import socket
from collections.abc import Iterator

import pytest

from shared.email.engine import DeliveryEngine
from shared.email.errors import EmailSenderConfigError, EmailValidationError, UnknownTemplateError
from shared.email.interface import OutcomeKind, SendOutcome
from shared.email.messages import PreparedMessage, RenderedMessage
from shared.email.senders import build_email_sender
from shared.email.senders.local import LocalEmailSink
from shared.email.settings import EmailSettings
from shared.email.store import DeliveryStatus, InMemoryDeliveryStore
from shared.email.templates import TemplateRenderer

TOKEN = "tok_ABC-123_xyz$weird"
EMAIL = "user@example.com"


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    def refuse(*_: object, **__: object) -> None:
        raise AssertionError("network connection attempted")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    yield


def prepared(
    key: str, *, email: str | None = EMAIL, template_id: str = "verification"
) -> PreparedMessage:
    return PreparedMessage(
        recipient_email=email,
        template_id=template_id,
        data={"verify_url": f"http://localhost:5173/verify-email?token={TOKEN}"},
        locale="ar",
        idempotency_key=key,
        correlation_ref="ref",
    )


class FlakySender:
    name = "flaky"

    def __init__(self, failures: int) -> None:
        self.failures = failures
        self.calls: list[str] = []

    async def send(self, message: RenderedMessage) -> SendOutcome:
        self.calls.append(message.idempotency_key)
        if len(self.calls) <= self.failures:
            return SendOutcome(OutcomeKind.TRANSIENT_FAILURE, "try again")
        return SendOutcome(OutcomeKind.SENT)


def engine(sender: LocalEmailSink | FlakySender, store: InMemoryDeliveryStore) -> DeliveryEngine:
    return DeliveryEngine(
        sender=sender,
        renderer=TemplateRenderer(),
        store=store,
        max_attempts=3,
        dedup_window_seconds=600,
    )


async def test_local_send_records_message_and_dedups() -> None:
    sink, store = LocalEmailSink(), InMemoryDeliveryStore()
    subject = engine(sink, store)

    state = await subject.submit(prepared("k1"))
    duplicate = await subject.submit(prepared("k1"))

    assert state.status is DeliveryStatus.SENT
    assert duplicate.status is DeliveryStatus.SENT
    assert len(sink.recorded) == 1
    message = sink.recorded[0].message
    assert f"token={TOKEN}" in message.body
    assert message.direction == "rtl"
    assert all(TOKEN not in repr(s) and EMAIL not in repr(s) for s in store.states)


async def test_rejections_happen_before_any_attempt() -> None:
    sink, store = LocalEmailSink(), InMemoryDeliveryStore()
    subject = engine(sink, store)

    with pytest.raises(EmailValidationError) as missing:
        await subject.submit(prepared("", template_id=""))
    with pytest.raises(UnknownTemplateError):
        await subject.submit(prepared("k2", template_id="newsletter"))
    with pytest.raises(EmailValidationError):
        await subject.submit(prepared("k3", email=None))

    assert missing.value.missing_fields == ("template_id", "idempotency_key")
    assert sink.recorded == ()
    [unresolved] = store.states
    assert unresolved.status is DeliveryStatus.FAILED and unresolved.attempts == 0


async def test_transient_failures_retry_up_to_max_attempts() -> None:
    recovers, exhausted = FlakySender(failures=2), FlakySender(failures=5)

    sent = await engine(recovers, InMemoryDeliveryStore()).submit(prepared("k4"))
    failed = await engine(exhausted, InMemoryDeliveryStore()).submit(prepared("k5"))

    assert (sent.status, sent.attempts, len(set(recovers.calls))) == (DeliveryStatus.SENT, 3, 1)
    assert (failed.status, len(exhausted.calls)) == (DeliveryStatus.FAILED, 3)


def test_sender_selection() -> None:
    assert isinstance(build_email_sender(EmailSettings()), LocalEmailSink)
    for value in ("", "ses", "sendgrid"):
        with pytest.raises(EmailSenderConfigError, match="EMAIL_SENDER"):
            build_email_sender(EmailSettings(email_sender=value))
