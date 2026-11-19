"""job-service thread emails through the shared Email_Capability (threads 16.1 to 16.6,
16.10, 16.12, 14.9, 14.13). Pure: an in-memory delivery store and a recording sender."""

import uuid

import pytest
from shared.email.engine import DeliveryEngine, digest
from shared.email.interface import OutcomeKind, SendOutcome
from shared.email.messages import RenderedMessage
from shared.email.store import DeliveryStatus, InMemoryDeliveryStore
from shared.email.templates import TemplateRenderer

from app.clients.identity import Contact
from app.services.thread_email import EmailThreadNotifier, plain_subject
from app.services.thread_notifications import EmailKind, ThreadEmail
from tests.factories import FakeIdentity

MARKER = "BODY-MARKER-77"
REFERRER_ID = uuid.uuid4()
ADMIN_ID = uuid.uuid4()


class RecordingSender:
    name = "recording"

    def __init__(self) -> None:
        self.sent: list[RenderedMessage] = []

    async def send(self, message: RenderedMessage) -> SendOutcome:
        self.sent.append(message)
        return SendOutcome(OutcomeKind.SENT, None)


def build(
    identity: FakeIdentity,
) -> tuple[EmailThreadNotifier, RecordingSender, InMemoryDeliveryStore]:
    sender = RecordingSender()
    store = InMemoryDeliveryStore()
    engine = DeliveryEngine(
        sender=sender,
        renderer=TemplateRenderer(),
        store=store,
        max_attempts=3,
        dedup_window_seconds=600,
    )
    return EmailThreadNotifier(engine=engine, identity=identity), sender, store


def email(kind: EmailKind, **extra: object) -> ThreadEmail:
    values: dict[str, object] = {
        "kind": kind,
        "thread_id": uuid.uuid4(),
        "recipient_account_id": REFERRER_ID,
        "recipient_role": "referrer",
        "subject": "Role <script>alert(1)</script>\r\nBcc: x@evil.example",
        "link": "http://frontend.test/referrer/threads/t1",
        "idempotency_key": f"k-{uuid.uuid4()}",
        **extra,
    }
    return ThreadEmail(**values)  # type: ignore[arg-type]


@pytest.mark.parametrize(("locale", "direction"), [("en", "ltr"), ("ar", "rtl"), ("he", "rtl")])
async def test_immediate_from_hl_in_the_recipients_language(locale: str, direction: str) -> None:
    identity = FakeIdentity(contacts={REFERRER_ID: Contact("r@example.com", locale)})
    notifier, sender, store = build(identity)
    item = email(EmailKind.IMMEDIATE, author_label="HL")
    await notifier.send(item)
    (message,) = sender.sent
    assert (message.locale, message.direction) == (locale, direction)
    assert message.recipient_email == "r@example.com"
    assert "http://frontend.test/referrer/threads/t1" in message.body
    assert "<script>alert(1)</script>" in message.body  # literal, never interpreted
    assert "Bcc" not in message.subject and "script" not in message.subject
    assert MARKER not in message.body
    # The Delivery_Record holds no subject and no rendered body (16.12).
    state = await store.find_active(digest(item.idempotency_key), within_seconds=600)
    assert state is not None and state.status is DeliveryStatus.SENT
    assert "Role" not in repr(state) and "script" not in repr(state)


async def test_digest_reports_the_count_without_an_author() -> None:
    identity = FakeIdentity(contacts={ADMIN_ID: Contact("a@example.com", "en")})
    notifier, sender, _ = build(identity)
    await notifier.send(
        email(
            EmailKind.DIGEST, recipient_account_id=ADMIN_ID, recipient_role="admin", message_count=4
        )
    )
    (message,) = sender.sent
    assert "New messages: 4" in message.body
    assert "HL wrote" not in message.body and "referrer wrote" not in message.body


async def test_referrer_message_to_hl_uses_the_referrer_template() -> None:
    identity = FakeIdentity(contacts={ADMIN_ID: Contact("a@example.com", "zz")})
    notifier, sender, _ = build(identity)
    await notifier.send(
        email(EmailKind.IMMEDIATE, recipient_account_id=ADMIN_ID, author_label="Referrer")
    )
    (message,) = sender.sent
    assert message.locale == "en"  # unsupported locale falls back to en (16.2)
    assert "A referrer wrote" in message.body


async def test_inactive_recipient_gets_nothing_and_no_record() -> None:
    notifier, sender, store = build(FakeIdentity())
    await notifier.send(email(EmailKind.IMMEDIATE, author_label="HL"))
    assert sender.sent == []
    assert await store.find_active("anything", within_seconds=600) is None


async def test_unresolvable_recipient_is_a_terminal_failure_without_attempt() -> None:
    identity = FakeIdentity(available=False)
    notifier, sender, store = build(identity)
    item = email(EmailKind.IMMEDIATE, author_label="HL")
    await notifier.send(item)
    assert sender.sent == []
    state = await store.find_active(digest(item.idempotency_key), within_seconds=600)
    assert state is not None and state.status is DeliveryStatus.FAILED and state.attempts == 0
    assert "Role" not in repr(state)


def test_plain_subject_neutralises_control_and_format_characters() -> None:
    assert plain_subject("a\r\nb‮c\x00d") == "a  b c d"
    assert plain_subject("مرحبا <b>x</b>") == "مرحبا <b>x</b>"
