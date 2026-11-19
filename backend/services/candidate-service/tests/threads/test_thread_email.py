"""candidate-service thread emails through the shared Email_Capability (threads 16.1 to
16.6, 16.10, 16.12, 14.9, 14.13). Pure: an in-memory store and a recording sender."""

import uuid

import pytest
from shared.email.engine import DeliveryEngine, digest
from shared.email.interface import OutcomeKind, SendOutcome
from shared.email.messages import RenderedMessage
from shared.email.store import DeliveryStatus, InMemoryDeliveryStore
from shared.email.templates import TemplateRenderer

from app.clients.identity import (
    AccountNotFoundError,
    IdentityUnavailableError,
    ResolvedRecipient,
)
from app.services.thread_email import EmailThreadNotifier, plain_subject
from app.services.thread_notifications import EmailKind, ThreadEmail

SUBJECT = "Interview <i>prep</i>\r\nBcc: x@evil.example ‮"


class Contacts:
    def __init__(self, contacts: dict[str, ResolvedRecipient], *, available: bool = True) -> None:
        self.contacts = contacts
        self.available = available

    async def get_contact(self, account_id: str) -> ResolvedRecipient:
        if not self.available:
            raise IdentityUnavailableError("down")
        if account_id not in self.contacts:
            raise AccountNotFoundError("none")
        return self.contacts[account_id]


class RecordingSender:
    name = "recording"

    def __init__(self) -> None:
        self.sent: list[RenderedMessage] = []

    async def send(self, message: RenderedMessage) -> SendOutcome:
        self.sent.append(message)
        return SendOutcome(OutcomeKind.SENT, None)


def build(contacts: Contacts) -> tuple[EmailThreadNotifier, RecordingSender, InMemoryDeliveryStore]:
    sender, store = RecordingSender(), InMemoryDeliveryStore()
    engine = DeliveryEngine(
        sender=sender,
        renderer=TemplateRenderer(),
        store=store,
        max_attempts=3,
        dedup_window_seconds=600,
    )
    return EmailThreadNotifier(engine=engine, identity=contacts), sender, store


def email(kind: EmailKind, recipient: str = "cand-1", **extra: object) -> ThreadEmail:
    values: dict[str, object] = {
        "kind": kind,
        "thread_id": uuid.uuid4(),
        "recipient_account_id": recipient,
        "recipient_role": "candidate",
        "subject": SUBJECT,
        "link": "http://frontend.test/candidate/threads/t1",
        "idempotency_key": f"k-{uuid.uuid4()}",
        **extra,
    }
    return ThreadEmail(**values)  # type: ignore[arg-type]


@pytest.mark.parametrize(("locale", "direction"), [("en", "ltr"), ("ar", "rtl"), ("he", "rtl")])
async def test_immediate_to_candidate_in_their_language(locale: str, direction: str) -> None:
    notifier, sender, store = build(
        Contacts({"cand-1": ResolvedRecipient("c@example.com", locale)})
    )
    item = email(EmailKind.IMMEDIATE, author_label="HL")
    await notifier.send(item)
    (message,) = sender.sent
    assert (message.locale, message.direction) == (locale, direction)
    assert (
        "<i>prep</i>" in message.body
        and "http://frontend.test/candidate/threads/t1" in message.body
    )
    assert "Bcc" not in message.subject and "\r" not in message.body
    assert "admin" not in message.body.lower()  # HL only, never an individual admin
    state = await store.find_active(digest(item.idempotency_key), within_seconds=600)
    assert state is not None and state.status is DeliveryStatus.SENT
    assert "Interview" not in repr(state) and state.correlation_ref.startswith("cthread:")


async def test_candidate_message_to_hl_and_digest_count() -> None:
    notifier, sender, _ = build(Contacts({"admin-1": ResolvedRecipient("a@example.com", "en")}))
    await notifier.send(
        email(EmailKind.IMMEDIATE, "admin-1", recipient_role="admin", author_label="Candidate")
    )
    await notifier.send(email(EmailKind.DIGEST, "admin-1", recipient_role="admin", message_count=5))
    assert "A candidate wrote" in sender.sent[0].body
    assert "New messages: 5" in sender.sent[1].body


async def test_inactive_recipient_is_skipped_without_a_record() -> None:
    notifier, sender, store = build(Contacts({}))
    item = email(EmailKind.IMMEDIATE, author_label="HL")
    await notifier.send(item)
    assert sender.sent == []
    assert await store.find_active(digest(item.idempotency_key), within_seconds=600) is None


async def test_unresolvable_recipient_is_terminal_failed_without_attempt() -> None:
    notifier, sender, store = build(Contacts({}, available=False))
    item = email(EmailKind.IMMEDIATE, author_label="HL")
    await notifier.send(item)
    state = await store.find_active(digest(item.idempotency_key), within_seconds=600)
    assert sender.sent == []
    assert state is not None and state.status is DeliveryStatus.FAILED and state.attempts == 0


def test_plain_subject() -> None:
    assert plain_subject("a\nb‏c") == "a b c"
