"""Nothing leaks across Roles, nothing lets a Candidate and a Referrer talk, and the
role schemas are published (referral-requests 5.9, 6.9, 8.14, 8.16, 10.6-10.10,
11.10, 11.11; 13.6)."""

import json
import uuid
from typing import Any

import pytest

from app.core.config import get_settings
from app.db.base import Base
from app.main import create_app
from app.models.application import Application
from app.models.enums import ReferralStatus
from app.services.session import Role
from tests.conftest import Api, requires_db

S = ReferralStatus
CANDIDATE_NAME = "Dana Haddad"


@pytest.mark.integration
@requires_db
async def test_role_payloads_carry_only_their_own_fields(api: Api) -> None:
    owner = uuid.uuid4()
    candidate_headers = api.sign_in(Role.CANDIDATE)
    admin_headers = api.sign_in(Role.HL_ADMIN)
    referrer_headers = api.sign_in(Role.REFERRER, owner)
    applicant = api.session(candidate_headers).account_id
    admin_id = api.session(admin_headers).account_id
    api.env.candidates.add_summary(applicant, CANDIDATE_NAME)
    record_id = api.env.candidates.summaries[applicant].record_id
    job = api.env.jobs.add_referral(posted_by=owner)

    created = await api.client.post(
        "/candidate/referral-requests",
        json={"job_id": str(job.id), "consent_acknowledgement": True},
        headers=candidate_headers,
    )
    request_id = created.json()["id"]
    forwarded = await api.client.post(
        f"/admin/referral-requests/{request_id}/forward", headers=admin_headers
    )
    answered = await api.client.post(
        f"/referrer/referral-requests/{request_id}/respond",
        json={"outcome": "Referred"},
        headers=referrer_headers,
    )
    assert forwarded.status_code == answered.status_code == 200

    candidate_text = " ".join(
        [created.text]
        + [
            (await api.client.get(path, headers=candidate_headers)).text
            for path in (
                "/candidate/referral-requests",
                f"/candidate/referral-requests/{request_id}",
                f"/candidate/referral-requests/{request_id}/history",
                f"/candidate/referral-requests/by-job/{job.id}",
            )
        ]
    )
    # The actor Role may say "Referrer" (4.4); no Referrer identity, link or HL id may appear.
    for forbidden in (
        str(owner),
        job.application_link,
        "posted_by",
        "owning_referrer",
        str(admin_id),
    ):
        assert forbidden not in candidate_text, forbidden

    referrer_bodies: list[dict[str, Any]] = [answered.json()]
    referrer_bodies.append(
        (
            await api.client.get(
                f"/referrer/referral-requests/{request_id}", headers=referrer_headers
            )
        ).json()
    )
    referrer_bodies += (
        await api.client.get("/referrer/referral-requests", headers=referrer_headers)
    ).json()["items"]
    for body in referrer_bodies:
        assert body["candidate_full_name"] == CANDIDATE_NAME
        assert not {k for k in body if k.startswith("candidate_")} - {
            "candidate_full_name",
            "candidate_details_available",
        }
        text = json.dumps(body)
        for forbidden in (
            str(applicant),
            str(record_id),
            "Approved_Active",
            str(admin_id),
            "history",
            "actor",
            "@",
        ):
            assert forbidden not in text, forbidden

    admin_text = (
        await api.client.get(f"/admin/referral-requests/{request_id}", headers=admin_headers)
    ).text
    admin_text += (await api.client.get("/admin/referral-requests", headers=admin_headers)).text
    for forbidden in ("note", "write_up", "one_on_one", "assessment", "score"):
        assert forbidden not in admin_text.lower(), forbidden
    assert job.application_link not in admin_text


@pytest.mark.integration
@requires_db
async def test_errors_carry_no_internals(api: Api) -> None:
    settings = get_settings()
    headers = api.sign_in(Role.CANDIDATE)
    api.env.jobs.unavailable = True
    responses = [
        await api.client.post(
            "/candidate/referral-requests",
            json={"job_id": str(uuid.uuid4()), "consent_acknowledgement": True},
            headers=headers,
        ),
        await api.client.get(f"/candidate/referral-requests/{uuid.uuid4()}", headers=headers),
        await api.client.post("/candidate/referral-requests", json={"x": 1}, headers=headers),
        await api.client.get("/admin/referral-requests", headers=headers),
    ]
    for response in responses:
        assert set(response.json()) == {"error"}
        text = response.text
        for forbidden in (
            "Traceback",
            'File "',
            settings.job_service_base_url,
            settings.identity_service_base_url,
            settings.candidate_service_base_url,
            settings.job_internal_api_key,
            settings.identity_internal_api_key,
            settings.candidate_internal_key,
        ):
            assert forbidden not in text
        for header in response.headers.values():
            assert settings.job_internal_api_key not in header


@pytest.mark.integration
@requires_db
async def test_requests_create_no_thread_and_touch_no_application(api: Api) -> None:
    owner = uuid.uuid4()
    applicant = api.sign_in(Role.CANDIDATE)
    me = api.session(applicant)
    job = api.env.jobs.add_referral(posted_by=owner)
    application_id = await api.env.new_application(me, job_id=job.id)
    before = await api.env.row(application_id)
    timeline_before = len(await api.env.timeline(application_id))

    request = await api.env.request_referral(me, job.id)
    await api.client.post(
        f"/admin/referral-requests/{request.id}/forward", headers=api.sign_in(Role.HL_ADMIN)
    )
    await api.client.post(
        f"/referrer/referral-requests/{request.id}/respond",
        json={"outcome": "Referred"},
        headers=api.sign_in(Role.REFERRER, owner),
    )

    after = await api.env.row(application_id)
    assert (after.status, after.status_changed_at) == (before.status, before.status_changed_at)
    assert len(await api.env.timeline(application_id)) == timeline_before
    assert len(await api.env.rows()) == 1
    # No outbound call to any thread capability: the peers are the three fakes only,
    # and none of them has a thread method that was called.
    assert not hasattr(api.env.candidates, "create_thread")


def test_no_table_endpoint_or_field_lets_candidate_and_referrer_talk() -> None:
    tables = set(Base.metadata.tables)
    assert not {t for t in tables if "thread" in t or "message" in t}
    referral_columns = {
        c.name
        for t in ("referral_request", "referral_request_history")
        for c in Base.metadata.tables[t].columns
    }
    for word in ("message", "note", "reason", "comment", "text", "body", "thread"):
        assert not any(word in c for c in referral_columns), word

    schema = create_app().openapi()
    referral_paths = [p for p in schema["paths"] if "referral-requests" in p]
    assert referral_paths and not [p for p in schema["paths"] if "thread" in p or "message" in p]
    inputs = {
        name: component
        for name, component in schema["components"]["schemas"].items()
        if name in {"ReferralRequestCreateIn", "ReferralAdminActionIn", "ReferralResponseIn"}
    }
    assert set(inputs) == {"ReferralRequestCreateIn", "ReferralAdminActionIn", "ReferralResponseIn"}
    assert set(inputs["ReferralRequestCreateIn"]["properties"]) == {
        "job_id",
        "consent_acknowledgement",
    }
    assert set(inputs["ReferralAdminActionIn"].get("properties", {})) == set()
    assert set(inputs["ReferralResponseIn"]["properties"]) == {"outcome"}
    for component in inputs.values():
        assert component.get("additionalProperties") is False


def test_openapi_publishes_the_three_separate_role_schemas() -> None:
    schema = create_app().openapi()
    components = schema["components"]["schemas"]
    candidate = set(components["ReferralRequestCandidateRead"]["properties"])
    admin = set(components["ReferralRequestAdminDetail"]["properties"])
    referrer = set(components["ReferralRequestReferrerRead"]["properties"])
    assert {
        "ReferralHistoryCandidateRead",
        "ReferralRequestCandidatePage",
        "ReferralRequestAdminListItem",
        "AdminReferralRequestPage",
        "ReferralHistoryAdminRead",
        "ReferrerReferralRequestPage",
    } <= set(components)
    assert "candidate_account_id" not in candidate and "owning_referrer_account_id" not in candidate
    assert "candidate_account_id" in admin and "history" in admin
    assert {k for k in referrer if k.startswith("candidate_")} == {
        "candidate_full_name",
        "candidate_details_available",
    }
    paths = schema["paths"]
    assert paths["/candidate/referral-requests/{request_id}"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]["$ref"].endswith("/ReferralRequestCandidateRead")
    assert paths["/admin/referral-requests/{request_id}"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]["$ref"].endswith("/ReferralRequestAdminDetail")
    assert paths["/referrer/referral-requests/{request_id}"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]["$ref"].endswith("/ReferralRequestReferrerRead")


def test_application_model_is_untouched_by_referrals() -> None:
    assert "referral" not in " ".join(c.name for c in Application.__table__.columns)
