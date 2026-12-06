"""Public job responses expose only Public_Job_Fields (public-job-board-cv-match 6.5, 7.8,
12.1-12.4, 15.4). Reuses the real-database harness of ``test_public_jobs``."""

import json
import uuid
from datetime import timedelta

import pytest

from app.models.enums import JobSource, JobStatus
from tests.api.test_public_jobs import BASE, TODAY, Harness, harness  # noqa: F401
from tests.conftest import requires_db

pytestmark = [pytest.mark.integration, requires_db]

CARD_FIELDS = {
    "id",
    "title",
    "company_name",
    "location",
    "is_remote",
    "seniority",
    "expiry_date",
    "referral_available",
}
PAGE_FIELDS = {
    "id",
    "title",
    "company_name",
    "location",
    "is_remote",
    "employment_type",
    "seniority",
    "description",
    "required_skills",
    "expiry_date",
    "referral_available",
}
SENSITIVE_KEYS = {
    "application_link",
    "referral_link",
    "posted_by",
    "poster",
    "referrer",
    "referrer_id",
    "status",
    "status_history",
    "history",
    "revision",
    "source",
    "salary",
    "salary_min",
    "salary_max",
    "salary_currency",
    "nice_to_have_skills",
    "closed_reason",
    "closed_at",
    "created_at",
    "updated_at",
    "referral_count",
    "application_count",
    "count",
    "total",
    "duplicate_flag",
    "notes",
}
PERSON_KEYS = {"candidate", "candidate_id", "match", "matches", "score", "band", "explanation"}
# Values seeded by the harness that must never reach an anonymous reader.
SECRET_TEXT = ("acme.example", "ref=sara", "10000", "20000", "ILS", "HL_Posted")


def assert_clean(text: str, poster: uuid.UUID | None = None) -> None:
    lowered = text.lower()
    for secret in SECRET_TEXT:
        assert secret.lower() not in lowered, secret
    if poster is not None:
        assert str(poster) not in text


async def test_list_and_one_job_have_exactly_the_public_fields(harness: Harness) -> None:  # noqa: F811
    hl = await harness.job("HL job")
    referral = await harness.job("Referral job", source=JobSource.REFERRAL)

    listing = await harness.client.get(BASE)
    assert listing.status_code == 200
    assert set(listing.json()) == {"items", "next_cursor"}
    items = listing.json()["items"]
    assert {str(hl.id), str(referral.id)} <= {i["id"] for i in items}
    for item in items:
        assert set(item) == CARD_FIELDS
    mine = [i for i in items if i["id"] in {str(hl.id), str(referral.id)}]
    assert_clean(json.dumps(mine), hl.posted_by)
    assert_clean(json.dumps(mine), referral.posted_by)
    assert "Go" not in {s for i in mine for s in i.values() if isinstance(s, str)}

    for job in (hl, referral):
        response = await harness.client.get(f"{BASE}/{job.id}")
        assert response.status_code == 200
        body = response.json()
        assert set(body) == PAGE_FIELDS
        assert not SENSITIVE_KEYS & set(body)
        assert not PERSON_KEYS & set(body)
        assert body["required_skills"] == ["Python"]
        assert_clean(response.text, job.posted_by)


async def test_referral_available_is_true_exactly_for_referral_jobs(harness: Harness) -> None:  # noqa: F811
    hl = await harness.job("HL job")
    referral = await harness.job("Referral job", source=JobSource.REFERRAL)

    cards = {i["id"]: i for i in (await harness.client.get(BASE)).json()["items"]}
    assert cards[str(hl.id)]["referral_available"] is False
    assert cards[str(referral.id)]["referral_available"] is True
    for job, expected in ((hl, False), (referral, True)):
        body = (await harness.client.get(f"{BASE}/{job.id}")).json()
        assert body["referral_available"] is expected


async def test_empty_and_error_results_leak_nothing(harness: Harness) -> None:  # noqa: F811
    # The dev database may hold other Open_Jobs, so "empty" is a search that matches none.
    empty = await harness.client.get(f"{BASE}?q=nothing-matches-this")
    assert empty.status_code == 200
    assert empty.json() == {"items": [], "next_cursor": None}

    hidden = await harness.job("Secret title", company="Secret Co", status=JobStatus.PAUSED)
    for response in (
        await harness.client.get(f"{BASE}/{hidden.id}"),
        await harness.client.get(f"{BASE}/not-a-uuid"),
        await harness.client.get(f"{BASE}?limit=0"),
        await harness.client.get(f"{BASE}?cursor=nope"),
    ):
        assert response.status_code in (404, 422)
        assert "Secret" not in response.text
        assert_clean(response.text, hidden.posted_by)


async def test_unknown_closed_expired_and_hidden_jobs_are_indistinguishable(
    harness: Harness,  # noqa: F811
) -> None:
    closed = await harness.job("Closed", status=JobStatus.CLOSED)
    expired = await harness.job("Expired", expiry=TODAY - timedelta(days=1))
    hidden = await harness.job("Hidden", status=JobStatus.PAUSED)
    unknown = uuid.uuid4()

    responses = [
        await harness.client.get(f"{BASE}/{job_id}")
        for job_id in (unknown, closed.id, expired.id, hidden.id)
    ]
    reference = responses[0]
    assert reference.status_code == 404
    assert reference.json()["error"]["code"] == "job_not_open"
    for response in responses[1:]:
        assert response.status_code == reference.status_code
        assert response.json() == reference.json()
        assert response.headers["content-type"] == reference.headers["content-type"]
        assert response.headers.get("cache-control") == reference.headers.get("cache-control")


async def test_no_session_is_served_and_no_candidate_data_appears(harness: Harness) -> None:  # noqa: F811
    job = await harness.job("Open job", source=JobSource.REFERRAL)

    for path in (BASE, f"{BASE}/{job.id}"):
        response = await harness.client.get(path)
        assert response.status_code == 200
        assert "set-cookie" not in response.headers
        payload = response.json()
        nodes = payload.get("items", [payload])
        for node in nodes:
            assert not PERSON_KEYS & set(node)
        lowered = response.text.lower()
        for word in ("candidate", "match", "score"):
            assert word not in lowered, word
