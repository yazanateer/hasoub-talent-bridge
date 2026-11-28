"""The job_alert Template (job-alerts 3.3; requirements 3.2 to 3.7, NFR 3.1).

Plain text, like every shared Template (requirements 3.2 and NFR 3.2 as amended
2026-11-28). The job list arrives already rendered in ``${jobs}``; these tests
check the fixed text the Template adds around it.
"""

import re

import pytest

from shared.email.messages import Locale
from shared.email.templates import TEMPLATE_DIR, TemplateRenderer

LOCALES: tuple[Locale, ...] = ("en", "ar", "he")
DATA = {
    "jobs": "JOBS-BLOCK\n",
    "more": "MORE-LINE\n",
    "matches_url": "http://localhost:5173/candidate/matches",
    "stop_url": "http://localhost:5173/job-alerts/stop?token=abc.def",
    "settings_url": "http://localhost:5173/account",
}
# The guide-not-a-promise sentence (3.3), per locale.
GUIDE = {
    "en": "The match level is a guide, not a promise. You can apply to any job",
    "ar": "مستوى الملاءمة دليل وليس وعدًا. يمكنك التقديم لأي وظيفة",
    "he": "רמת ההתאמה היא כיוון ולא הבטחה. אפשר להגיש מועמדות לכל משרה",
}
# Words that would promise what applying leads to (3.4), per locale.
PROMISES = {
    "en": re.compile(r"\b(accept|shortlist|interview|contact you|hire|guarantee)", re.I),
    "ar": re.compile(r"قبول|ستُقبل|مقابلة|سيتواصل|توظيف|مضمون|نضمن"),
    "he": re.compile(r"תתקבל|קבלה|ראיון|ייצרו קשר|יצרו איתך|גיוס|מובטח|מבטיחים"),
}


def _template_text(locale: str) -> str:
    return (TEMPLATE_DIR / "job_alert" / f"{locale}.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("locale", "resolved", "direction"),
    [("en", "en", "ltr"), ("ar", "ar", "rtl"), ("he", "he", "rtl"), ("fr", "en", "ltr")],
)
def test_every_locale_renders_with_its_direction(
    locale: str, resolved: str, direction: str
) -> None:
    text = TemplateRenderer().render_text("job_alert", locale, DATA)
    assert (text.locale, text.direction) == (resolved, direction)
    assert "JOBS-BLOCK" in text.body and "MORE-LINE" in text.body
    assert text.subject and "JOBS-BLOCK" not in text.subject


@pytest.mark.parametrize("locale", LOCALES)
def test_the_template_asks_for_exactly_the_list_and_the_three_links(locale: Locale) -> None:
    placeholders = TemplateRenderer().registry.get("job_alert", locale).placeholders
    assert placeholders == {"jobs", "more", "matches_url", "stop_url", "settings_url"}


@pytest.mark.parametrize("locale", LOCALES)
def test_the_links_and_the_guide_sentence_are_in_every_language(locale: str) -> None:
    body = TemplateRenderer().render_text("job_alert", locale, DATA).body
    assert GUIDE[locale] in body
    for name in ("matches_url", "stop_url", "settings_url"):
        # Each link on a line of its own, so right-to-left text never wraps around it.
        assert f"\n{DATA[name]}\n" in body, name


@pytest.mark.parametrize("locale", LOCALES)
def test_no_score_no_promise_and_no_long_dash(locale: str) -> None:
    text = _template_text(locale)
    assert not re.search(r"\d", text), "the fixed text holds no number (3.6)"
    assert not PROMISES[locale].search(text), PROMISES[locale].search(text)
    assert "—" not in text and "–" not in text


def test_an_empty_more_line_leaves_no_placeholder() -> None:
    body = TemplateRenderer().render_text("job_alert", "en", {**DATA, "more": ""}).body
    assert "$" not in body and "MORE-LINE" not in body
