"""The HL_Admin routes over HTTP (Requirements 5, 6.4, 7.5-7.8, 7.11)."""

import uuid

import pytest

from app.models.enums import ApplicationStatus
from app.services.session import Role
from tests.conftest import Api, requires_db

pytestmark = [pytest.mark.integration, requires_db]

BASE = "/admin/applications"
S = ApplicationStatus


async def test_list_with_filters_enrichment_and_active_count(api: Api) -> None:
    hl = api.sign_in(Role.HL_ADMIN)
    candidate_headers = api.sign_in(Role.CANDIDATE)
    me = api.session(candidate_headers)
    api.env.candidates.add_summary(me.account_id, "Dana Haddad")
    job = api.env.jobs.add()
    submitted = await api.env.new_application(me, S.SUBMITTED, job_id=job.id)
    api.env.clock.advance(minutes=1)
    withdrawn = await api.env.new_application(me, S.WITHDRAWN)

    everything = await api.client.get(BASE, headers=hl)
    assert everything.status_code == 200
    body = everything.json()
    assert [i["id"] for i in body["items"]] == [str(withdrawn), str(submitted)]
    assert body["active_count"] == 1 and body["next_cursor"] is None
    item = body["items"][1]
    assert item["candidate_account_id"] == str(me.account_id)
    assert item["candidate"]["full_name"] == "Dana Haddad"
    assert item["candidate"]["lifecycle_state"] == "Approved_Active"
    assert item["candidate_details_available"] is True
    assert item["job"]["title"] == job.title and item["job_details_available"] is True
    assert item["needs_attention"] is False and item["submission_marker_at"] is not None
    assert set(item["candidate"]) == {"record_id", "full_name", "lifecycle_state"}

    by_status = await api.client.get(f"{BASE}?status=Submitted", headers=hl)
    assert [i["id"] for i in by_status.json()["items"]] == [str(submitted)]
    by_job = await api.client.get(f"{BASE}?job_id={job.id}", headers=hl)
    assert [i["id"] for i in by_job.json()["items"]] == [str(submitted)]
    by_candidate = await api.client.get(f"{BASE}?candidate_account_id={uuid.uuid4()}", headers=hl)
    assert by_candidate.json() == {"items": [], "next_cursor": None, "active_count": 0}
    flagged = await api.client.get(f"{BASE}?needs_attention=true", headers=hl)
    assert flagged.json()["items"] == []

    paged = await api.client.get(f"{BASE}?limit=1", headers=hl)
    cursor = paged.json()["next_cursor"]
    assert cursor and paged.json()["active_count"] == 1
    rest = await api.client.get(BASE, params={"limit": 1, "cursor": cursor}, headers=hl)
    assert [i["id"] for i in rest.json()["items"]] == [str(submitted)]

    for query in ("status=Ghosted", "limit=101", "limit=0", "job_id=x", "needs_attention=maybe"):
        response = await api.client.get(f"{BASE}?{query}", headers=hl)
        assert response.status_code == 422, query


async def test_detail_shows_fields_job_candidate_and_timeline(api: Api) -> None:
    hl = api.sign_in(Role.HL_ADMIN)
    me = api.session(api.sign_in(Role.CANDIDATE))
    application_id = await api.env.new_application(me, S.SUBMITTED)

    response = await api.client.get(f"{BASE}/{application_id}", headers=hl)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "Submitted" and body["placement_status"] is None
    assert body["candidate"] is None and body["candidate_details_available"] is False
    assert [
        (t["from_status"], t["to_status"], t["actor_id"], t["actor_kind"], t["is_override"])
        for t in body["timeline"]
    ] == [
        (None, "Interested", str(me.account_id), "Candidate", False),
        ("Interested", "Submitted", str(me.account_id), "Candidate", False),
    ]
    assert (await api.client.get(f"{BASE}/{uuid.uuid4()}", headers=hl)).status_code == 404


async def test_override_flow(api: Api) -> None:
    hl = api.sign_in(Role.HL_ADMIN)
    admin_id = api.session(hl).account_id
    me = api.session(api.sign_in(Role.CANDIDATE))
    application_id = await api.env.new_application(me)
    url = f"{BASE}/{application_id}/override"

    response = await api.client.post(url, json={"status": "Hired"}, headers=hl)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "Hired" and body["placement_status"] == "Pending"
    last = body["timeline"][-1]
    assert last["actor_id"] == str(admin_id) and last["actor_kind"] == "HL_Admin"
    assert last["is_override"] is True and last["from_status"] == "Interested"

    same = await api.client.post(url, json={"status": "Hired"}, headers=hl)
    assert same.status_code == 200 and len(same.json()["timeline"]) == 2

    out = await api.client.post(url, json={"status": "Rejected"}, headers=hl)
    assert out.status_code == 200 and out.json()["status"] == "Rejected"

    for bad in ({"status": "Stale"}, {"status": "Nope"}, {}, {"status": "Offer", "job_id": "x"}):
        response = await api.client.post(url, json=bad, headers=hl)
        assert response.status_code == 422, bad
    assert (
        await api.client.post(
            f"{BASE}/{uuid.uuid4()}/override", json={"status": "Hired"}, headers=hl
        )
    ).status_code == 404


async def test_there_is_no_route_to_create_edit_or_delete(api: Api) -> None:
    hl = api.sign_in(Role.HL_ADMIN)
    application_id = await api.env.new_application(api.session(api.sign_in(Role.CANDIDATE)))
    for method, path in (
        ("POST", BASE),
        ("PUT", f"{BASE}/{application_id}"),
        ("PATCH", f"{BASE}/{application_id}"),
        ("DELETE", f"{BASE}/{application_id}"),
        ("DELETE", f"{BASE}/{application_id}/timeline"),
        ("PATCH", f"{BASE}/{application_id}/timeline/1"),
    ):
        response = await api.client.request(method, path, json={}, headers=hl)
        assert response.status_code in (404, 405), (method, path)
    assert len(await api.env.rows()) == 1
