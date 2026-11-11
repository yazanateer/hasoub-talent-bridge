"""The erasure-completed notice: localized, carries no personal data, never logs the address."""

import logging

import pytest
from shared.email.messages import PreparedMessage
from shared.email.templates import TemplateRenderer

from app.services.notifications import LoggingNotifier


@pytest.mark.parametrize("locale", ["en", "ar", "he"])
def test_template_renders_in_each_locale_without_personal_data(locale: str) -> None:
    rendered = TemplateRenderer().render(
        PreparedMessage(
            recipient_email="dana@example.com",
            template_id="candidate_erasure_completed",
            data={},
            locale=locale,
            idempotency_key="erasure:d1",
            correlation_ref="erasure:d1",
        )
    )
    assert rendered.locale == locale
    assert rendered.direction == ("ltr" if locale == "en" else "rtl")
    assert "dana" not in rendered.subject + rendered.body
    assert "$" not in rendered.body  # no unfilled placeholder


async def test_logging_notifier_never_logs_the_address(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO):
        await LoggingNotifier().notify_erasure_completed(
            contact_email="dana@example.com", locale="he", deletion_request_id="d1"
        )
    assert "d1" in caplog.text and "dana@example.com" not in caplog.text
