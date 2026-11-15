"""The nudge notifier (8.8, 8.9, 8.10, NFR 2.3, NFR 4.2)."""

import logging
import uuid

import pytest
from shared.email.engine import DeliveryEngine
from shared.email.interface import OutcomeKind
from shared.email.store import InMemoryDeliveryStore
from shared.email.templates import TemplateRenderer

from app.clients.identity import Recipient
from app.core.config import ApplicationServiceConfigError, Settings
from app.services.notifications import (
    EmailNudgeNotifier,
    LoggingNudgeNotifier,
    build_notifier,
    nudge_key,
)
from tests.fakes import CapturingSender

DB = "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy"
APP_ID = uuid.uuid4()
ADDRESS = "dana.haddad@example.com"


def _engine(
    sender: CapturingSender, *, dedup: int = 600
) -> tuple[DeliveryEngine, InMemoryDeliveryStore]:
    store = InMemoryDeliveryStore()
    engine = DeliveryEngine(
        sender=sender,
        renderer=TemplateRenderer(),
        store=store,
        max_attempts=2,
        dedup_window_seconds=dedup,
    )
    return engine, store


async def _send(notifier: EmailNudgeNotifier, *, locale: str | None = "en", cycle: int = 1):  # type: ignore[no-untyped-def]
    return await notifier.send_nudge(
        application_id=APP_ID,
        cycle=cycle,
        recipient=Recipient(email=ADDRESS, locale=locale),
        job_title="Backend Engineer",
        company_name="Acme",
    )


@pytest.mark.parametrize(
    ("locale", "direction", "marker"),
    [("en", "ltr", "Hello"), ("ar", "rtl", "مرحبًا"), ("he", "rtl", "שלום")],
)
async def test_email_uses_the_template_in_the_recipients_locale(
    locale: str, direction: str, marker: str
) -> None:
    sender = CapturingSender()
    engine, store = _engine(sender)
    notifier = EmailNudgeNotifier(engine, link_base_url="https://app.example/")

    outcome = await _send(notifier, locale=locale)

    assert outcome.sent
    message = sender.messages[0]
    assert message.recipient_email == ADDRESS
    assert message.locale == locale and message.direction == direction
    assert marker in message.body
    assert "Backend Engineer" in message.body and "Acme" in message.body
    assert "Acme" in message.subject
    assert "https://app.example/candidate/applications" in message.body
    assert message.idempotency_key == nudge_key(APP_ID, 1) == f"application-nudge:{APP_ID}:1"
    assert store.states[0].template_id == "application_nudge"
    # Nothing internal in the message.
    for word in ("score", "Score", "assessment", "note"):
        assert word not in message.body


async def test_unknown_locale_falls_back_to_english() -> None:
    sender = CapturingSender()
    notifier = EmailNudgeNotifier(_engine(sender)[0], link_base_url="http://localhost:5173")
    assert (await _send(notifier, locale="fr")).sent
    assert sender.messages[0].locale == "en"


async def test_same_cycle_is_sent_once_and_a_new_cycle_again() -> None:
    sender = CapturingSender()
    notifier = EmailNudgeNotifier(_engine(sender)[0], link_base_url="http://localhost:5173")
    assert (await _send(notifier, cycle=1)).sent
    assert (await _send(notifier, cycle=1)).sent  # deduplicated by the engine
    assert len(sender.messages) == 1
    assert (await _send(notifier, cycle=2)).sent
    assert len(sender.messages) == 2


async def test_delivery_failure_is_a_failed_outcome_and_logs_no_address(
    caplog: pytest.LogCaptureFixture,
) -> None:
    sender = CapturingSender()
    sender.outcome = OutcomeKind.TERMINAL_FAILURE
    notifier = EmailNudgeNotifier(_engine(sender)[0], link_base_url="http://localhost:5173")
    with caplog.at_level(logging.DEBUG):
        first = await _send(notifier)
        again = await _send(notifier)
    assert not first.sent and first.attempted
    # Inside the dedup window the engine returns the earlier failure without a
    # new send: that is not another failed attempt.
    assert not again.sent and not again.attempted
    assert ADDRESS not in caplog.text and "dana" not in caplog.text
    assert str(APP_ID) in caplog.text


async def test_capability_error_is_a_failed_outcome_and_logs_no_address(
    caplog: pytest.LogCaptureFixture,
) -> None:
    sender = CapturingSender()
    notifier = EmailNudgeNotifier(_engine(sender)[0], link_base_url="http://localhost:5173")
    with caplog.at_level(logging.DEBUG):
        outcome = await notifier.send_nudge(
            application_id=APP_ID,
            cycle=1,
            recipient=Recipient(email="", locale="en"),
            job_title="Backend Engineer",
            company_name="Acme",
        )
    assert not outcome.sent
    assert sender.messages == []
    assert ADDRESS not in caplog.text


async def test_logging_notifier_logs_only_the_application_and_cycle(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO):
        outcome = await LoggingNudgeNotifier().send_nudge(
            application_id=APP_ID,
            cycle=3,
            recipient=Recipient(email=ADDRESS, locale="ar"),
            job_title="Backend Engineer",
            company_name="Acme",
        )
    assert outcome.sent
    assert str(APP_ID) in caplog.text
    assert ADDRESS not in caplog.text and "Acme" not in caplog.text


def test_build_notifier_selects_by_configuration() -> None:
    engine = _engine(CapturingSender())[0]

    def settings(value: str) -> Settings:
        return Settings.model_validate({"database_url": DB, "notifier": value})

    assert isinstance(
        build_notifier(settings("logging"), email_engine=engine), LoggingNudgeNotifier
    )
    assert isinstance(build_notifier(settings("email"), email_engine=engine), EmailNudgeNotifier)
    with pytest.raises(ApplicationServiceConfigError, match="NOTIFIER"):
        build_notifier(settings("sms"), email_engine=engine)
