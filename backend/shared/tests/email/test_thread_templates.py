"""Thread notification Templates (threads Requirements 16.2 to 16.5, 16.10)."""

import pytest

from shared.email.templates import TemplateRenderer

IMMEDIATE = (
    "thread_message_from_hl",
    "thread_message_from_candidate",
    "thread_message_from_referrer",
)
SUBJECT = "<b>Interview</b> مقابلة‮ https://x.example"
LINK = "http://localhost:5173/candidate/threads/abc"


@pytest.mark.parametrize("template_id", [*IMMEDIATE, "thread_digest"])
@pytest.mark.parametrize(
    ("locale", "resolved", "direction"),
    [("en", "en", "ltr"), ("ar", "ar", "rtl"), ("he", "he", "rtl"), ("fr", "en", "ltr")],
)
def test_every_locale_renders_with_direction_and_fallback(
    template_id: str, locale: str, resolved: str, direction: str
) -> None:
    data = {"thread_subject": SUBJECT, "thread_link": LINK, "message_count": "3"}
    text = TemplateRenderer().render_text(template_id, locale, data)
    assert (text.locale, text.direction) == (resolved, direction)
    # The Thread_Subject is in the body, verbatim, and never in the subject line.
    assert SUBJECT in text.body and SUBJECT not in text.subject
    assert LINK in text.body


@pytest.mark.parametrize("template_id", IMMEDIATE)
def test_immediate_needs_no_body_or_count(template_id: str) -> None:
    placeholders = TemplateRenderer().registry.get(template_id, "en").placeholders
    assert placeholders == {"thread_subject", "thread_link"}


def test_digest_reports_the_count_and_no_author() -> None:
    renderer = TemplateRenderer()
    assert renderer.registry.get("thread_digest", "he").placeholders == {
        "thread_subject",
        "thread_link",
        "message_count",
    }
    text = renderer.render_text(
        "thread_digest", "en", {"thread_subject": "s", "thread_link": LINK, "message_count": "4"}
    )
    assert "New messages: 4" in text.body
    for label in ("HL wrote", "candidate wrote", "referrer wrote"):
        assert label not in text.body
