"""JobAlertNotifier and the job_alert email (job-alerts 3.3).

Requirements 3.1 to 3.7, NFR 2.2, NFR 3.1. The email is plain text (3.2 and
NFR 3.2 as amended 2026-11-28). Rendering uses the shared TemplateRenderer and
delivery the shared engine, with the local sink and an in-memory store.
"""

import dataclasses
import logging
import re
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from shared.email.engine import DeliveryEngine
from shared.email.interface import OutcomeKind, SendOutcome
from shared.email.messages import RenderedMessage
from shared.email.senders.local import LocalEmailSink
from shared.email.store import InMemoryDeliveryStore
from shared.email.templates import TemplateRenderer

from app.clients.identity import Contact
from app.models.matching_enums import Band
from app.services.job_alert_email import (
    AlertJob,
    JobAlertNotifier,
    alert_key,
    render_jobs,
)
from app.services.job_alert_token import verify_stop_token

NOW = datetime(2026, 11, 28, 7, 0, tzinfo=UTC)
DAY = date(2026, 11, 28)
SECRET = "test-stop-link-secret"
BASE = "http://localhost:5173"
ACCOUNT = "acc-7f3a"
JOBS = [
    AlertJob("job-1", "Backend Engineer", "Acme (invented)", "Haifa", None, Band.RECOMMENDED),
    AlertJob("job-2", "Data Analyst", "Example Cloud Ltd", None, "remote", Band.RECOMMENDED),
]
GUIDE = {
    "en": "The match level is a guide, not a promise.",
    "ar": "مستوى الملاءمة دليل وليس وعدًا.",
    "he": "רמת ההתאמה היא כיוון ולא הבטחה.",
}
BAND = {"en": "Match level: Recommended", "ar": "مستوى الملاءمة: موصى به", "he": "רמת התאמה: מומלץ"}
REMOTE = {"en": "Remote", "ar": "عن بُعد", "he": "מרחוק"}


def notifier(engine: Any = None) -> JobAlertNotifier:
    return JobAlertNotifier(
        engine, link_base_url=BASE + "/", link_secret=SECRET, link_ttl_days=90, clock=lambda: NOW
    )


def render(locale: str, jobs: list[AlertJob] = JOBS, more: int = 0) -> tuple[Any, str, str]:
    prepared = notifier().prepare(
        account_identifier=ACCOUNT,
        business_date=DAY,
        contact=Contact(email="dana@example.org", locale=locale),  # type: ignore[arg-type]
        jobs=jobs,
        more_count=more,
    )
    text = TemplateRenderer().render_text("job_alert", prepared.locale, prepared.data)
    return prepared, text.subject, text.body


# --- what the email says (3.1 to 3.7) ------------------------------------------------


@pytest.mark.parametrize("locale", ["en", "ar", "he"])
def test_each_job_shows_title_company_place_band_and_link(locale: str) -> None:
    _, _, body = render(locale)
    first = (
        "Backend Engineer\nAcme (invented)\nHaifa\n"
        + BAND[locale]
        + f"\n{BASE}/candidate/jobs/job-1\n"
    )
    second = (
        "Data Analyst\nExample Cloud Ltd\n"
        + REMOTE[locale]
        + "\n"
        + BAND[locale]
        + f"\n{BASE}/candidate/jobs/job-2\n"
    )
    assert first in body and second in body
    assert body.index(first) < body.index(second)


@pytest.mark.parametrize(("locale", "direction"), [("en", "ltr"), ("ar", "rtl"), ("he", "rtl")])
def test_the_email_is_in_the_candidates_language(locale: str, direction: str) -> None:
    prepared, subject, body = render(locale)
    assert prepared.locale == locale
    text = TemplateRenderer().render_text("job_alert", prepared.locale, prepared.data)
    assert text.direction == direction
    assert GUIDE[locale] in body


@pytest.mark.parametrize("locale", ["en", "ar", "he"])
def test_the_links_to_matches_stop_and_settings_are_there(locale: str) -> None:
    prepared, _, body = render(locale)
    assert f"\n{BASE}/candidate/matches\n" in body
    assert f"\n{BASE}/account\n" in body
    [stop] = re.findall(rf"{re.escape(BASE)}/job-alerts/stop\?token=(\S+)", body)
    assert verify_stop_token(stop, secret=SECRET, now=NOW) == ACCOUNT


@pytest.mark.parametrize("locale", ["en", "ar", "he"])
def test_no_number_but_the_more_count_and_none_in_the_job_lines(locale: str) -> None:
    _, _, body = render(locale, more=7)
    without_links = re.sub(r"https?://\S+", "", body)
    assert re.findall(r"\d+", without_links) == ["7"]


def test_the_more_line_only_when_there_are_more(locale: str = "en") -> None:
    _, _, none = render(locale, more=0)
    _, _, some = render(locale, more=4)
    assert "More new jobs" not in none
    assert "More new jobs on your matches page: 4" in some


def test_the_context_is_the_list_and_three_links_only() -> None:
    prepared, _, _ = render("en")
    assert set(prepared.data) == {"jobs", "more", "matches_url", "stop_url", "settings_url"}
    fields = {field.name for field in dataclasses.fields(AlertJob)}
    assert fields == {"job_id", "title", "company_name", "location", "remote", "band"}
    banned = ("score", "note", "write_up", "assessment", "explanation", "candidate", "record")
    assert not any(word in name for name in fields | set(prepared.data) for word in banned)


def test_a_line_break_in_a_value_stays_inside_its_line() -> None:
    job = AlertJob(
        "job-3", "Senior\nEngineer", "Acme\r\nLtd", " Tel  Aviv ", None, Band.RECOMMENDED
    )
    data = render_jobs([job], 0, "en", BASE)
    assert data["jobs"].splitlines()[:3] == ["Senior Engineer", "Acme Ltd", "Tel Aviv"]


def test_a_job_with_no_location_and_not_remote_has_no_place_line() -> None:
    job = AlertJob("job-4", "Engineer", "Acme", None, "hybrid", Band.RECOMMENDED)
    assert render_jobs([job], 0, "en", BASE)["jobs"].splitlines()[:3] == [
        "Engineer",
        "Acme",
        "Match level: Recommended",
    ]


def test_an_alert_with_no_job_is_refused() -> None:
    with pytest.raises(ValueError):
        render("en", jobs=[])


# --- the idempotency key (2.1, 5.3) --------------------------------------------------


def test_one_key_per_account_and_day_within_sixty_four_characters() -> None:
    assert alert_key(ACCOUNT, DAY) == "job-alert:2026-11-28:acc-7f3a"
    assert alert_key(ACCOUNT, DAY) != alert_key(ACCOUNT, DAY + timedelta(days=1))
    uuid_like = "0b9a4c1e-2f6d-4f8a-9c3b-7e1d5a6f2b40"
    assert alert_key(uuid_like, DAY).endswith(uuid_like)
    long_one = alert_key("x" * 64, DAY)
    assert len(long_one) <= 64 and long_one != alert_key("y" * 64, DAY)


# --- sending through the shared engine (5.2, 5.3, NFR 2.2) ------------------------------


class FailingSink(LocalEmailSink):
    async def send(self, message: RenderedMessage) -> SendOutcome:
        return SendOutcome(OutcomeKind.TERMINAL_FAILURE, "refused")


def engine(sink: LocalEmailSink) -> DeliveryEngine:
    return DeliveryEngine(
        sender=sink,
        renderer=TemplateRenderer(),
        store=InMemoryDeliveryStore(),
        max_attempts=1,
        dedup_window_seconds=86_400,
    )


async def send(service: JobAlertNotifier, locale: str = "he") -> bool:
    return await service.send(
        account_identifier=ACCOUNT,
        business_date=DAY,
        contact=Contact(email="dana@example.org", locale=locale),  # type: ignore[arg-type]
        jobs=JOBS,
        more_count=0,
    )


async def test_a_sent_alert_is_true_and_reaches_the_sink_in_its_language() -> None:
    sink = LocalEmailSink()
    assert await send(notifier(engine(sink))) is True
    [recorded] = sink.recorded
    assert recorded.message.locale == "he" and recorded.message.direction == "rtl"
    assert recorded.message.recipient_email == "dana@example.org"
    assert GUIDE["he"] in recorded.message.body


async def test_the_same_day_twice_sends_one_email() -> None:
    sink = LocalEmailSink()
    service = notifier(engine(sink))
    assert await send(service) is True
    assert await send(service) is True
    assert len(sink.recorded) == 1


async def test_a_failed_send_is_false_and_logs_no_address(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.WARNING)
    assert await send(notifier(engine(FailingSink()))) is False
    assert ACCOUNT in caplog.text
    assert "dana@example.org" not in caplog.text
