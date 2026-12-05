"""Referral-request emails (referral-requests Requirement 9; 13.6, 13.7).

The unit tests drive EmailReferralNotifier with the real templates, an in-memory
delivery store and a capturing sender. The integration tests go through the
service, so each email is checked against the committed transition.
"""

import logging
import re
import uuid

import pytest
from shared.email.engine import DeliveryEngine
from shared.email.interface import OutcomeKind
from shared.email.store import DeliveryStatus, InMemoryDeliveryStore
from shared.email.templates import TemplateRenderer
from sqlalchemy import select

from app.clients.identity import IdentityUnavailableError, Recipient
from app.models.email_delivery import EmailDeliveryRecord
from app.models.enums import ReferralStatus
from app.services.errors import TransitionNotPermitted
from app.services.referral_notifications import EmailReferralNotifier, referral_email_key
from tests.conftest import Env, requires_db
from tests.fakes import (
    CapturingSender,
    FakeIdentityClient,
    FakeJobClient,
    admin,
    candidate,
    referrer,
)

S = ReferralStatus
REQUEST = uuid.uuid4()
CANDIDATE = uuid.uuid4()
REFERRER = uuid.uuid4()
HL_1, HL_2 = uuid.uuid4(), uuid.uuid4()
CANDIDATE_EMAIL = "dana.haddad@example.com"
REFERRER_EMAIL = "senior.engineer@initech.example"
CANDIDATE_NAME = "Dana Haddad"


def _setup(
    *, candidate_locale: str | None = "en", outcome: OutcomeKind = OutcomeKind.SENT
) -> tuple[
    EmailReferralNotifier, CapturingSender, InMemoryDeliveryStore, FakeIdentityClient, FakeJobClient
]:
    sender = CapturingSender()
    sender.outcome = outcome
    store = InMemoryDeliveryStore()
    engine = DeliveryEngine(
        sender=sender,
        renderer=TemplateRenderer(),
        store=store,
        max_attempts=2,
        dedup_window_seconds=600,
    )
    identity = FakeIdentityClient()
    identity.hl_recipients = [
        Recipient(email="hl1@hasoub.example", locale="ar", account_id=HL_1),
        Recipient(email="hl2@hasoub.example", locale="he", account_id=HL_2),
    ]
    identity.contacts[CANDIDATE] = Recipient(email=CANDIDATE_EMAIL, locale=candidate_locale)
    identity.contacts[REFERRER] = Recipient(email=REFERRER_EMAIL, locale="en")
    jobs = FakeJobClient()
    notifier = EmailReferralNotifier(engine, identity, jobs, link_base_url="https://app.example/")
    return notifier, sender, store, identity, jobs


def _no_forbidden_content(text: str, *, application_link: str = "careers.example") -> None:
    for forbidden in (
        CANDIDATE_NAME,
        CANDIDATE_EMAIL,
        application_link,
        str(REFERRER),
        REFERRER_EMAIL,
    ):
        assert forbidden not in text, forbidden


async def test_created_emails_each_hl_recipient_once_in_their_locale() -> None:
    notifier, sender, store, _, _ = _setup()

    await notifier.request_created(REQUEST)
    await notifier.request_created(REQUEST)  # a repeated delivery sends nothing new (9.5)

    assert sorted(m.recipient_email for m in sender.messages) == [
        "hl1@hasoub.example",
        "hl2@hasoub.example",
    ]
    by_address = {m.recipient_email: m for m in sender.messages}
    assert by_address["hl1@hasoub.example"].locale == "ar"
    assert by_address["hl2@hasoub.example"].locale == "he"
    for message in sender.messages:
        assert "https://app.example/admin/referral-requests" in message.body
        _no_forbidden_content(message.subject + message.body)
    assert {m.idempotency_key for m in sender.messages} == {
        referral_email_key(REQUEST, S.REQUESTED, str(HL_1)),
        referral_email_key(REQUEST, S.REQUESTED, str(HL_2)),
    }
    assert {s.template_id for s in store.states} == {"referral_request_created"}


async def test_forwarded_emails_the_owning_referrer_once() -> None:
    notifier, sender, _, _, _ = _setup()

    await notifier.request_forwarded(REQUEST, REFERRER)
    await notifier.request_forwarded(REQUEST, REFERRER)

    (message,) = sender.messages
    assert message.recipient_email == REFERRER_EMAIL
    assert f"https://app.example/referrer/referral-requests/{REQUEST}" in message.body
    assert REFERRER_EMAIL not in message.body
    _no_forbidden_content(message.subject + message.body.replace(REFERRER_EMAIL, ""))


@pytest.mark.parametrize(
    ("locale", "direction", "marker"),
    [
        ("en", "ltr", "Hello"),
        ("ar", "rtl", "مرحبًا"),
        ("he", "rtl", "שלום"),
        ("fr", "ltr", "Hello"),
        (None, "ltr", "Hello"),
    ],
)
@pytest.mark.parametrize("outcome", [S.REFERRED, S.DECLINED])
async def test_outcome_emails_the_candidate_in_their_locale(
    locale: str | None, direction: str, marker: str, outcome: S
) -> None:
    notifier, sender, _, _, jobs = _setup(candidate_locale=locale)
    job = jobs.add_referral(title="Data Engineer", company_name="Globex", posted_by=REFERRER)

    await notifier.request_answered(REQUEST, outcome, CANDIDATE, job.id)
    await notifier.request_answered(REQUEST, outcome, CANDIDATE, job.id)

    (message,) = sender.messages
    assert message.recipient_email == CANDIDATE_EMAIL
    assert message.direction == direction and marker in message.body
    assert "Data Engineer" in message.body and "Globex" in message.body
    assert f"https://app.example/candidate/referral-requests/{REQUEST}" in message.body
    _no_forbidden_content(message.subject + message.body, application_link=job.application_link)


async def test_outcome_without_job_details_when_the_job_contract_is_down() -> None:
    notifier, sender, store, _, jobs = _setup()
    jobs.unavailable = True

    await notifier.request_answered(REQUEST, S.DECLINED, CANDIDATE, uuid.uuid4())

    (message,) = sender.messages
    assert f"/candidate/referral-requests/{REQUEST}" in message.body
    assert store.states[0].template_id == "referral_request_declined_no_job"


async def test_hl_recipients_unavailable_records_a_failure_and_sends_nothing() -> None:
    notifier, sender, store, identity, _ = _setup()
    identity.hl_recipients_error = IdentityUnavailableError("down")

    await notifier.request_created(REQUEST)

    assert sender.messages == []
    (state,) = store.states
    assert state.status is DeliveryStatus.FAILED and state.outcome == "recipient unresolved"


async def test_no_hl_recipient_records_a_failure() -> None:
    notifier, sender, store, identity, _ = _setup()
    identity.hl_recipients = []
    await notifier.request_created(REQUEST)
    assert sender.messages == [] and store.states[0].status is DeliveryStatus.FAILED


async def test_missing_contact_records_a_failure_without_raising() -> None:
    notifier, sender, store, identity, _ = _setup()
    del identity.contacts[REFERRER]
    await notifier.request_forwarded(REQUEST, REFERRER)
    assert sender.messages == [] and store.states[0].status is DeliveryStatus.FAILED


async def test_delivery_failure_is_recorded_and_not_raised(
    caplog: pytest.LogCaptureFixture,
) -> None:
    notifier, sender, store, _, _ = _setup(outcome=OutcomeKind.TERMINAL_FAILURE)
    with caplog.at_level(logging.DEBUG):
        await notifier.request_forwarded(REQUEST, REFERRER)
    assert store.states[-1].status is DeliveryStatus.FAILED
    # No address in this service's log lines (9.8).
    ours = [r for r in caplog.records if r.name.startswith("app.")]
    assert ours and all(REFERRER_EMAIL not in r.getMessage() for r in ours)


async def test_retry_after_a_failure_sends_no_second_email() -> None:
    notifier, sender, _, _, _ = _setup(outcome=OutcomeKind.TERMINAL_FAILURE)
    await notifier.request_forwarded(REQUEST, REFERRER)
    sender.outcome = OutcomeKind.SENT
    await notifier.request_forwarded(REQUEST, REFERRER)
    assert sender.messages == []


async def test_declined_text_is_identical_whoever_declined() -> None:
    """The notifier is never told who declined, so the text cannot differ (9.6)."""
    import inspect

    from app.services.referral_notifications import ReferralNotifier

    params = inspect.signature(ReferralNotifier.request_answered).parameters
    assert set(params) == {"self", "request_id", "outcome", "candidate_account_id", "job_id"}


# --- Through the service, against the committed rows ----------------------------------


def _normalized(body: str) -> str:
    return re.sub(r"[0-9a-f-]{36}", "<id>", body)


@pytest.mark.integration
@requires_db
async def test_one_email_per_recipient_per_event_and_none_for_rejections(env: Env) -> None:
    owner = uuid.uuid4()
    applicant = candidate()
    env.identity.hl_recipients = [
        Recipient(email="hl@hasoub.example", locale="en", account_id=HL_1)
    ]
    env.identity.contacts[owner] = Recipient(email=REFERRER_EMAIL, locale="he")
    env.identity.contacts[applicant.account_id] = Recipient(email=CANDIDATE_EMAIL, locale="ar")
    env.candidates.add_summary(applicant.account_id, CANDIDATE_NAME)
    job = env.jobs.add_referral(posted_by=owner)

    request = await env.request_referral(applicant, job.id)
    assert [m.recipient_email for m in env.email_sender.messages] == ["hl@hasoub.example"]

    await env.referrals(lambda s: s.forward(admin(), request.id))
    assert env.email_sender.messages[-1].recipient_email == REFERRER_EMAIL
    assert env.email_sender.messages[-1].locale == "he"

    # A rejected transition notifies no one (9.9).
    with pytest.raises(TransitionNotPermitted):
        await env.referrals(lambda s: s.forward(admin(), request.id))
    assert len(env.email_sender.messages) == 2

    await env.transition(referrer(owner), request.id, S.REFERRED)
    last = env.email_sender.messages[-1]
    assert last.recipient_email == CANDIDATE_EMAIL and last.locale == "ar"
    assert len(env.email_sender.messages) == 3
    for message in env.email_sender.messages:
        _no_forbidden_content(
            message.subject + message.body.replace(REFERRER_EMAIL, ""),
            application_link=job.application_link,
        )


@pytest.mark.integration
@requires_db
async def test_hl_and_referrer_declines_send_the_same_text(env: Env) -> None:
    owner = uuid.uuid4()
    bodies = []
    for decline_by_hl in (True, False):
        applicant = candidate()
        env.identity.contacts[applicant.account_id] = Recipient(email=CANDIDATE_EMAIL, locale="en")
        job = env.jobs.add_referral(posted_by=owner)
        request = await env.request_referral(applicant, job.id)
        await env.transition(admin(), request.id, S.SENT_TO_REFERRER)
        if decline_by_hl:
            await env.transition(admin(), request.id, S.DECLINED)
        else:
            await env.transition(referrer(owner), request.id, S.DECLINED)
        message = env.email_sender.messages[-1]
        assert message.recipient_email == CANDIDATE_EMAIL
        bodies.append((message.subject, _normalized(message.body)))
    assert bodies[0] == bodies[1]


@pytest.mark.integration
@requires_db
async def test_transition_stays_committed_when_delivery_fails(env: Env) -> None:
    owner = uuid.uuid4()
    env.email_sender.outcome = OutcomeKind.TERMINAL_FAILURE
    env.identity.contacts[owner] = Recipient(email=REFERRER_EMAIL, locale="en")
    job = env.jobs.add_referral(posted_by=owner)
    request = await env.request_referral(candidate(), job.id)

    row = await env.referrals(lambda s: s.forward(admin(), request.id))

    assert row.status is S.SENT_TO_REFERRER
    assert (await env.referral_row(request.id)).status is S.SENT_TO_REFERRER
    async with env.sessionmaker() as db:
        records = (await db.scalars(select(EmailDeliveryRecord))).all()
    assert {r.template_id: r.status for r in records}[
        "referral_request_forwarded"
    ] is DeliveryStatus.FAILED


@pytest.mark.integration
@requires_db
async def test_creation_stays_committed_when_identity_is_down(env: Env) -> None:
    env.identity.hl_recipients_error = IdentityUnavailableError("down")
    env.identity.contact_error = IdentityUnavailableError("down")
    job = env.jobs.add_referral()

    request = await env.request_referral(candidate(), job.id)

    assert request.status is S.REQUESTED
    assert len(await env.referral_rows()) == 1
    assert env.email_sender.messages == []
    async with env.sessionmaker() as db:
        records = (await db.scalars(select(EmailDeliveryRecord))).all()
    assert [(r.template_id, r.status) for r in records] == [
        ("referral_request_created", DeliveryStatus.FAILED)
    ]
