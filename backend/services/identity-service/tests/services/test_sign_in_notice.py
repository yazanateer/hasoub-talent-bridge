"""The "Google sign-in was added" notice (google-sign-in task 3.3, requirement 2.5)."""

import logging
from datetime import UTC, datetime

import pytest
from shared.email.messages import PreparedMessage
from shared.email.templates import TemplateRenderer

from app.services.google.sign_in import SignInMethodNotifier
from app.services.notifications import EmailTokenNotifier, LoggingTokenNotifier, notice_time

ADDED_AT = datetime(2026, 11, 27, 7, 30, tzinfo=UTC)  # 09:30 in Israel
DATA = {"added_at": "2026-11-27 09:30", "reset_url": "http://localhost:5173/forgot-password"}


class CapturingEngine:
    def __init__(self) -> None:
        self.submitted: list[PreparedMessage] = []

    async def submit(self, prepared: PreparedMessage) -> None:
        self.submitted.append(prepared)


def test_both_notifiers_can_send_the_notice() -> None:
    notifiers: list[SignInMethodNotifier] = [
        LoggingTokenNotifier(reveal_tokens=False),
        EmailTokenNotifier(CapturingEngine(), link_base_url="http://x"),  # type: ignore[arg-type]
    ]
    assert len(notifiers) == 2


def test_the_time_is_given_in_israel_time() -> None:
    assert notice_time(ADDED_AT) == "2026-11-27 09:30"


@pytest.mark.parametrize("locale", ["en", "ar", "he"])
def test_the_template_renders_in_every_language(locale: str) -> None:
    rendered = TemplateRenderer().render_text("sign_in_method_added", locale, DATA)

    assert "Google" in rendered.subject
    assert "2026-11-27 09:30" in rendered.body
    assert DATA["reset_url"] in rendered.body
    assert "—" not in rendered.body  # no em dash


def test_the_three_languages_are_not_copies_of_each_other() -> None:
    bodies = {
        locale: TemplateRenderer().render_text("sign_in_method_added", locale, DATA).body
        for locale in ("en", "ar", "he")
    }

    assert len(set(bodies.values())) == 3


async def test_the_email_notifier_submits_one_notice_per_link() -> None:
    engine = CapturingEngine()
    notifier = EmailTokenNotifier(engine, link_base_url="http://localhost:5173/")  # type: ignore[arg-type]

    await notifier.send_sign_in_method_added(email="Lina@Example.org", added_at=ADDED_AT)
    await notifier.send_sign_in_method_added(email="lina@example.org", added_at=ADDED_AT)

    first, second = engine.submitted
    assert first.template_id == "sign_in_method_added"
    assert first.recipient_email == "Lina@Example.org"
    assert first.data == DATA
    # The same link retried is the same message, so the engine sends it once.
    assert first.idempotency_key == second.idempotency_key
    assert "@" not in (first.correlation_ref or "")


async def test_the_logging_notifier_never_logs_the_address(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO):
        await LoggingTokenNotifier(reveal_tokens=True).send_sign_in_method_added(
            email="lina@example.org", added_at=ADDED_AT
        )

    assert "lina@example.org" not in caplog.text
    assert "2026-11-27 09:30" in caplog.text
