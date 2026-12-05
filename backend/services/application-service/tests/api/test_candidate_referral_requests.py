"""The Candidate referral routes over HTTP (referral-requests 1, 4.4, 5; 13.2)."""

import uuid
from datetime import datetime
from typing import Any

import pytest
from httpx import Response

from app.clients.candidate import LifecycleState
from app.models.enums import ReferralStatus
from app.services.session import Role
from tests.conftest import Api, requires_db

pytestmark = [pytest.mark.integration, requires_db]

BASE = "/candidate/referral-requests"
READ_FIELDS = {
    "id",
    "job_id",
    "status",
    "created_at",
    "status_changed_at",
    "job_title",
    "job_company_name",
    "job_details_available",
}


async def _create(api: Api, headers: dict[str, str], body: dict[str, Any]) -> Response:
    return await api.client.post(BASE, json=body, headers=headers)


async def _request(api: Api, headers: dict[str, str], job_id: uuid.UUID) -> dict[str, Any]:
    response = await _create(api, headers, {"job_id": str(job_id), "consent_acknowledgement": True})
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def _error(response: Response) -> dict[str, Any]:
    error: dict[str, Any] = response.json()["error"]
    return error


async def test_create_is_201_with_the_candidate_shape(api: Api) -> None:
    headers = api.sign_in(Role.CANDIDATE)
    job = api.env.jobs.add_referral(title="Data Engineer", company_name="Globex")

    body = await _request(api, headers, job.id)

    assert set(body) == READ_FIELDS
    assert body["status"] == "Requested"
    assert body["job_id"] == str(job.id)
    assert body["job_title"] == "Data Engineer" and body["job_company_name"] == "Globex"
    assert body["job_details_available"] is True
    created = datetime.fromisoformat(body["created_at"])
    assert created.utcoffset() is not None
    assert body["created_at"] == body["status_changed_at"]


async def test_create_error_envelopes(api: Api) -> None:
    headers = api.sign_in(Role.CANDIDATE)
    hl_job = api.env.jobs.add()
    closed = api.env.jobs.add_referral(is_open=False)

    for job_id, status, code in [
        (hl_job.id, 409, "job_not_referral"),
        (closed.id, 409, "job_not_open"),
        (uuid.uuid4(), 404, "not_found"),
    ]:
        response = await _create(
            api, headers, {"job_id": str(job_id), "consent_acknowledgement": True}
        )
        assert response.status_code == status
        assert _error(response)["code"] == code

    api.env.candidates.lifecycle = LifecycleState("Under_Review")
    forbidden = await _create(
        api,
        headers,
        {"job_id": str(api.env.jobs.add_referral().id), "consent_acknowledgement": True},
    )
    assert forbidden.status_code == 403
    assert _error(forbidden)["code"] == "referral_not_available"


async def test_duplicate_conflict_carries_id_and_status(api: Api) -> None:
    headers = api.sign_in(Role.CANDIDATE)
    job = api.env.jobs.add_referral()
    first = await _request(api, headers, job.id)

    again = await _create(api, headers, {"job_id": str(job.id), "consent_acknowledgement": True})
    assert again.status_code == 409
    error = _error(again)
    assert error["code"] == "referral_request_active"
    assert error["request_id"] == first["id"] and error["current_status"] == "Requested"

    await api.env.set_referral_status(uuid.UUID(first["id"]), ReferralStatus.REFERRED)
    answered = await _create(api, headers, {"job_id": str(job.id), "consent_acknowledgement": True})
    assert _error(answered)["code"] == "referral_request_answered"
    assert _error(answered)["current_status"] == "Referred"


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"job_id": "JOB"}, "consent_acknowledgement"),
        ({"job_id": "JOB", "consent_acknowledgement": False}, "consent_acknowledgement"),
        ({"job_id": "JOB", "consent_acknowledgement": None}, "consent_acknowledgement"),
        ({"job_id": "JOB", "consent_acknowledgement": "true"}, "consent_acknowledgement"),
        ({"job_id": "JOB", "consent_acknowledgement": 1}, "consent_acknowledgement"),
        ({"job_id": "JOB", "consent_acknowledgement": True, "message": "hi"}, "message"),
        (
            {"job_id": "JOB", "consent_acknowledgement": True, "candidate_account_id": "x"},
            "candidate_account_id",
        ),
        ({"job_id": "JOB", "consent_acknowledgement": True, "role": "HL_Admin"}, "role"),
        ({"job_id": "not-a-uuid", "consent_acknowledgement": True}, "job_id"),
        ({"job_id": "", "consent_acknowledgement": True}, "job_id"),
        ({"consent_acknowledgement": True}, "job_id"),
    ],
)
async def test_validation_errors_name_the_field(api: Api, body: dict[str, Any], field: str) -> None:
    headers = api.sign_in(Role.CANDIDATE)
    job = api.env.jobs.add_referral()
    if body.get("job_id") == "JOB":
        body = {**body, "job_id": str(job.id)}

    response = await _create(api, headers, body)

    assert response.status_code == 422
    assert _error(response)["code"] == "validation_error"
    assert _error(response)["field"] == field
    assert api.env.jobs.get_job_calls == []  # no Job call for an invalid body (1.15)
    assert not await api.env.referral_rows()


async def test_list_detail_by_job_and_history(api: Api) -> None:
    headers = api.sign_in(Role.CANDIDATE)
    jobs = [api.env.jobs.add_referral(title=f"Job {i}") for i in range(3)]
    created = []
    for job in jobs:
        created.append(await _request(api, headers, job.id))
        api.env.clock.advance(minutes=5)

    listed = await api.client.get(BASE, headers=headers)
    assert listed.status_code == 200
    page = listed.json()
    assert page["total_count"] == 3 and page["next_cursor"] is None
    assert [item["id"] for item in page["items"]] == [c["id"] for c in reversed(created)]
    assert set(page["items"][0]) == READ_FIELDS

    detail = await api.client.get(f"{BASE}/{created[0]['id']}", headers=headers)
    assert detail.status_code == 200 and detail.json()["job_title"] == "Job 0"

    by_job = await api.client.get(f"{BASE}/by-job/{jobs[1].id}", headers=headers)
    assert by_job.status_code == 200 and by_job.json()["id"] == created[1]["id"]

    history = await api.client.get(f"{BASE}/{created[0]['id']}/history", headers=headers)
    assert history.status_code == 200
    (entry,) = history.json()
    assert entry == {
        "to_status": "Requested",
        "actor_kind": "Candidate",
        "created_at": created[0]["created_at"],
    }


async def test_history_shows_status_role_and_time_only(api: Api) -> None:
    headers = api.sign_in(Role.CANDIDATE)
    owner = uuid.uuid4()
    job = api.env.jobs.add_referral(posted_by=owner)
    created = await _request(api, headers, job.id)
    request_id = uuid.UUID(created["id"])
    from tests.fakes import admin, referrer

    api.env.clock.advance(minutes=1)
    await api.env.referrals(lambda s: s.forward(admin(), request_id))
    api.env.clock.advance(minutes=1)
    await api.env.referrals(
        lambda s: s.respond(referrer(owner), request_id, ReferralStatus.REFERRED)
    )

    history = (await api.client.get(f"{BASE}/{request_id}/history", headers=headers)).json()
    assert [(e["to_status"], e["actor_kind"]) for e in history] == [
        ("Requested", "Candidate"),
        ("Sent_To_Referrer", "HL_Admin"),
        ("Referred", "Referrer"),
    ]
    assert all(set(e) == {"to_status", "actor_kind", "created_at"} for e in history)
    text = str(history) + (await api.client.get(f"{BASE}/{request_id}", headers=headers)).text
    assert str(owner) not in text


async def test_by_job_is_404_when_none(api: Api) -> None:
    headers = api.sign_in(Role.CANDIDATE)
    response = await api.client.get(f"{BASE}/by-job/{uuid.uuid4()}", headers=headers)
    assert response.status_code == 404 and _error(response)["code"] == "not_found"


async def test_empty_list(api: Api) -> None:
    page = (await api.client.get(BASE, headers=api.sign_in(Role.CANDIDATE))).json()
    assert page == {"items": [], "next_cursor": None, "total_count": 0}


async def test_paging_and_bounds(api: Api) -> None:
    headers = api.sign_in(Role.CANDIDATE)
    for _ in range(5):
        await _request(api, headers, api.env.jobs.add_referral().id)
        api.env.clock.advance(seconds=1)

    first = (await api.client.get(BASE, params={"limit": 2}, headers=headers)).json()
    assert len(first["items"]) == 2 and first["total_count"] == 5 and first["next_cursor"]
    seen = [i["id"] for i in first["items"]]
    cursor = first["next_cursor"]
    while cursor:
        page = (
            await api.client.get(BASE, params={"limit": 2, "cursor": cursor}, headers=headers)
        ).json()
        seen += [i["id"] for i in page["items"]]
        cursor = page["next_cursor"]
    assert len(seen) == len(set(seen)) == 5

    bad: list[tuple[dict[str, str | int], str]] = [
        ({"limit": 0}, "limit"),
        ({"limit": 101}, "limit"),
        ({"limit": "x"}, "limit"),
        ({"cursor": "%%%"}, "cursor"),
    ]
    for params, field in bad:
        response = await api.client.get(BASE, params=params, headers=headers)
        assert response.status_code == 422, params
        assert _error(response)["field"] == field


async def test_job_unavailable_degrades_reads(api: Api) -> None:
    headers = api.sign_in(Role.CANDIDATE)
    created = await _request(api, headers, api.env.jobs.add_referral().id)
    api.env.jobs.unavailable = True

    page = (await api.client.get(BASE, headers=headers)).json()
    (item,) = page["items"]
    assert item["id"] == created["id"] and item["status"] == "Requested"
    assert item["job_details_available"] is False
    assert item["job_title"] is None and item["job_company_name"] is None
    detail = (await api.client.get(f"{BASE}/{created['id']}", headers=headers)).json()
    assert detail["job_details_available"] is False


async def test_reads_survive_lifecycle_change_and_candidate_outage(api: Api) -> None:
    headers = api.sign_in(Role.CANDIDATE)
    created = await _request(api, headers, api.env.jobs.add_referral().id)
    api.env.candidates.lifecycle = LifecycleState("Placed")
    api.env.candidates.lookup_unavailable = True
    calls = len(api.env.candidates.lifecycle_calls)

    assert (await api.client.get(BASE, headers=headers)).json()["total_count"] == 1
    for path in (f"{BASE}/{created['id']}", f"{BASE}/{created['id']}/history"):
        assert (await api.client.get(path, headers=headers)).status_code == 200
    assert len(api.env.candidates.lifecycle_calls) == calls
    assert api.env.candidates.lookup_calls == []


async def test_other_candidates_request_is_an_identical_not_found(api: Api) -> None:
    mine = api.sign_in(Role.CANDIDATE)
    theirs = api.sign_in(Role.CANDIDATE)
    created = await _request(api, theirs, api.env.jobs.add_referral().id)

    for suffix in ("", "/history"):
        other = await api.client.get(f"{BASE}/{created['id']}{suffix}", headers=mine)
        missing = await api.client.get(f"{BASE}/{uuid.uuid4()}{suffix}", headers=mine)
        assert other.status_code == missing.status_code == 404
        assert other.content == missing.content
        assert dict(other.headers) == dict(missing.headers)
    assert (await api.client.get(BASE, headers=mine)).json()["total_count"] == 0
