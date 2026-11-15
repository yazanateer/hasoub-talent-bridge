"""The Candidate routes over HTTP (Requirements 1, 4, 6, 7; error envelope)."""

import uuid

import pytest

from app.services.session import Role
from tests.conftest import Api, requires_db

pytestmark = [pytest.mark.integration, requires_db]

BASE = "/candidate/applications"


async def _apply(api: Api, headers: dict[str, str], job_id: uuid.UUID):  # type: ignore[no-untyped-def]
    return await api.client.post(BASE, json={"job_id": str(job_id)}, headers=headers)


async def test_apply_is_201_then_200_for_the_existing_application(api: Api) -> None:
    headers = api.sign_in(Role.CANDIDATE)
    job = api.env.jobs.add()

    created = await _apply(api, headers, job.id)
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["created"] is True
    assert body["application_link"] == job.application_link
    assert body["job_is_open"] is True
    assert body["application"]["status"] == "Interested"
    assert body["application"]["allowed_statuses"] == ["Submitted", "Withdrawn"]
    assert body["application"]["job"] == {
        "title": job.title,
        "company_name": job.company_name,
        "is_open": True,
        "application_link": job.application_link,
    }
    assert set(body["application"]) == {
        "id",
        "job_id",
        "status",
        "created_at",
        "status_changed_at",
        "allowed_statuses",
        "job",
        "job_details_available",
    }

    again = await _apply(api, headers, job.id)
    assert again.status_code == 200
    assert again.json()["created"] is False
    assert again.json()["application"]["id"] == body["application"]["id"]


async def test_apply_error_envelopes(api: Api) -> None:
    from app.clients.candidate import LifecycleState

    headers = api.sign_in(Role.CANDIDATE)

    closed = await _apply(api, headers, api.env.jobs.add(is_open=False).id)
    assert closed.status_code == 409
    assert closed.json()["error"]["code"] == "job_not_open"
    assert "current_status" not in closed.json()["error"]

    missing = await _apply(api, headers, uuid.uuid4())
    assert missing.status_code == 404 and missing.json()["error"]["code"] == "not_found"

    api.env.candidates.lifecycle = LifecycleState("Under_Review")
    refused = await _apply(api, headers, api.env.jobs.add().id)
    assert refused.status_code == 403
    assert refused.json()["error"]["code"] == "apply_not_available"
    assert await api.env.rows() == []


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"job_id": "not-a-uuid"},
        {"job_id": str(uuid.uuid4()), "application_link": "https://evil.example"},
        {"job_id": str(uuid.uuid4()), "is_open": True},
        {"job_id": str(uuid.uuid4()), "status": "Hired"},
    ],
)
async def test_apply_rejects_unknown_or_malformed_fields(api: Api, body: dict[str, object]) -> None:
    response = await api.client.post(BASE, json=body, headers=api.sign_in(Role.CANDIDATE))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert await api.env.rows() == []


async def test_status_change_flow_and_conflict_envelope(api: Api) -> None:
    headers = api.sign_in(Role.CANDIDATE)
    application_id = (await _apply(api, headers, api.env.jobs.add().id)).json()["application"]["id"]
    url = f"{BASE}/{application_id}/status"

    submitted = await api.client.post(url, json={"status": "Submitted"}, headers=headers)
    assert submitted.status_code == 200
    assert submitted.json()["status"] == "Submitted"
    assert submitted.json()["allowed_statuses"] == ["Interviewing", "Rejected", "Withdrawn"]

    repeat = await api.client.post(url, json={"status": "Submitted"}, headers=headers)
    assert repeat.status_code == 200

    conflict = await api.client.post(url, json={"status": "Hired"}, headers=headers)
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "transition_not_permitted"
    assert conflict.json()["error"]["current_status"] == "Submitted"

    for bad in ({"status": "Stale"}, {"status": "Ghosted"}, {}, {"status": "Offer", "reason": "x"}):
        response = await api.client.post(url, json=bad, headers=headers)
        assert response.status_code == 422, bad
        assert response.json()["error"]["code"] == "validation_error"

    history = await api.client.get(f"{BASE}/{application_id}/history", headers=headers)
    assert history.status_code == 200
    assert [(h["from_status"], h["to_status"], h["actor_kind"]) for h in history.json()] == [
        (None, "Interested", "Candidate"),
        ("Interested", "Submitted", "Candidate"),
    ]
    assert set(history.json()[0]) == {"from_status", "to_status", "actor_kind", "created_at"}


async def test_list_read_and_by_job(api: Api) -> None:
    headers = api.sign_in(Role.CANDIDATE)
    job = api.env.jobs.add()
    application_id = (await _apply(api, headers, job.id)).json()["application"]["id"]

    listing = await api.client.get(BASE, headers=headers)
    assert listing.status_code == 200
    assert [i["id"] for i in listing.json()["items"]] == [application_id]
    assert listing.json()["next_cursor"] is None

    one = await api.client.get(f"{BASE}/{application_id}", headers=headers)
    assert one.status_code == 200 and one.json()["id"] == application_id

    # by-job is registered before /{id}: the literal segment is not read as an id.
    by_job = await api.client.get(f"{BASE}/by-job/{job.id}", headers=headers)
    assert by_job.status_code == 200 and by_job.json()["id"] == application_id
    none = await api.client.get(f"{BASE}/by-job/{uuid.uuid4()}", headers=headers)
    assert none.status_code == 404 and none.json()["error"]["code"] == "not_found"

    for query in ("limit=0", "limit=101", "cursor=garbage"):
        response = await api.client.get(f"{BASE}?{query}", headers=headers)
        assert response.status_code == 422, query


async def test_another_candidate_gets_404_everywhere(api: Api) -> None:
    owner = api.sign_in(Role.CANDIDATE)
    job = api.env.jobs.add()
    application_id = (await _apply(api, owner, job.id)).json()["application"]["id"]
    stranger = api.sign_in(Role.CANDIDATE)

    responses = [
        await api.client.get(f"{BASE}/{application_id}", headers=stranger),
        await api.client.get(f"{BASE}/{application_id}/history", headers=stranger),
        await api.client.get(f"{BASE}/by-job/{job.id}", headers=stranger),
        await api.client.post(
            f"{BASE}/{application_id}/status", json={"status": "Submitted"}, headers=stranger
        ),
    ]
    missing = await api.client.get(f"{BASE}/{uuid.uuid4()}", headers=stranger)
    for response in responses:
        assert response.status_code == 404
        assert response.json() == missing.json()  # identical to a truly missing row
    assert (await api.client.get(BASE, headers=stranger)).json()["items"] == []


async def test_candidate_filter_parameters_cannot_widen_the_scope(api: Api) -> None:
    owner = api.sign_in(Role.CANDIDATE)
    await _apply(api, owner, api.env.jobs.add().id)
    owner_id = api.session(owner).account_id
    stranger = api.sign_in(Role.CANDIDATE)

    response = await api.client.get(
        f"{BASE}?candidate_account_id={owner_id}&account_id={owner_id}&role=HL_Admin",
        headers=stranger,
    )
    assert response.status_code == 200 and response.json()["items"] == []


async def test_no_response_leaks_an_internal_address_or_key(api: Api) -> None:
    headers = api.sign_in(Role.CANDIDATE)
    api.env.jobs.unavailable = True
    response = await _apply(api, headers, uuid.uuid4())
    assert response.status_code == 503
    for secret in ("localhost", "8003", "internal-key", "local-dev"):
        assert secret not in response.text
