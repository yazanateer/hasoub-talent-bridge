"""The Referrer referral routes over HTTP (referral-requests 4.6, 8; 13.5)."""

import asyncio
import uuid
from typing import Any

import pytest
from httpx import Response

from app.models.enums import ReferralStatus
from app.services.session import Role
from tests.conftest import Api, requires_db
from tests.fakes import admin, candidate

pytestmark = [pytest.mark.integration, requires_db]

BASE = "/referrer/referral-requests"
S = ReferralStatus
READ_FIELDS = {
    "id",
    "status",
    "forwarded_at",
    "job_id",
    "job_title",
    "job_company_name",
    "job_details_available",
    "candidate_full_name",
    "candidate_details_available",
}


def _error(response: Response) -> dict[str, Any]:
    error: dict[str, Any] = response.json()["error"]
    return error


async def _forwarded(api: Api, owner: uuid.UUID, name: str = "Dana Haddad") -> uuid.UUID:
    applicant = candidate()
    api.env.candidates.add_summary(applicant.account_id, name)
    job = api.env.jobs.add_referral(
        posted_by=owner, title="Platform Engineer", company_name="Initech"
    )
    request = await api.env.request_referral(applicant, job.id)
    await api.env.referrals(lambda s: s.forward(admin(), request.id))
    return request.id


async def _unforwarded(api: Api, owner: uuid.UUID) -> uuid.UUID:
    job = api.env.jobs.add_referral(posted_by=owner)
    return (await api.env.request_referral(candidate(), job.id)).id


async def test_list_and_detail_show_only_own_forwarded_requests(api: Api) -> None:
    headers = api.sign_in(Role.REFERRER)
    me = api.session(headers).account_id
    mine = []
    for _ in range(3):
        mine.append(await _forwarded(api, me))
        api.env.clock.advance(minutes=1)
    await _unforwarded(api, me)
    await _forwarded(api, uuid.uuid4())
    await api.env.transition(admin(), mine[0], S.DECLINED)
    await api.env.transition(api.session(headers), mine[1], S.REFERRED)

    page = (await api.client.get(BASE, headers=headers)).json()

    assert page["total_count"] == 3 and page["next_cursor"] is None
    assert [i["id"] for i in page["items"]] == [str(x) for x in reversed(mine)]
    assert {i["status"] for i in page["items"]} == {"Sent_To_Referrer", "Referred", "Declined"}
    item = page["items"][0]
    assert set(item) == READ_FIELDS
    assert item["candidate_full_name"] == "Dana Haddad"
    assert item["job_title"] == "Platform Engineer" and item["job_company_name"] == "Initech"

    detail = await api.client.get(f"{BASE}/{mine[0]}", headers=headers)
    assert detail.status_code == 200
    assert set(detail.json()) == READ_FIELDS and detail.json()["status"] == "Declined"

    declined = (await api.client.get(BASE, params={"status": "Declined"}, headers=headers)).json()
    assert [i["id"] for i in declined["items"]] == [str(mine[0])]
    empty = (await api.client.get(BASE, params={"status": "Requested"}, headers=headers)).json()
    assert empty == {"items": [], "next_cursor": None, "total_count": 0}


async def test_bad_status_filter(api: Api) -> None:
    response = await api.client.get(
        BASE, params={"status": "Bogus"}, headers=api.sign_in(Role.REFERRER)
    )
    assert response.status_code == 422 and _error(response)["field"] == "status"


async def test_respond_referred_and_declined(api: Api) -> None:
    headers = api.sign_in(Role.REFERRER)
    me = api.session(headers).account_id
    first, second = await _forwarded(api, me), await _forwarded(api, me)

    referred = await api.client.post(
        f"{BASE}/{first}/respond", json={"outcome": "Referred"}, headers=headers
    )
    assert referred.status_code == 200 and referred.json()["status"] == "Referred"
    assert set(referred.json()) == READ_FIELDS
    declined = await api.client.post(
        f"{BASE}/{second}/respond", json={"outcome": "Declined"}, headers=headers
    )
    assert declined.status_code == 200 and declined.json()["status"] == "Declined"

    # Terminal requests are read-only.
    again = await api.client.post(
        f"{BASE}/{first}/respond", json={"outcome": "Declined"}, headers=headers
    )
    assert again.status_code == 409
    assert _error(again)["code"] == "transition_not_permitted"
    assert _error(again)["current_status"] == "Referred"
    assert len(await api.env.referral_history(first)) == 3


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"outcome": "Referred", "note": "great"}, "note"),
        ({"outcome": "Sent_To_Referrer"}, "outcome"),
        ({"outcome": "referred"}, "outcome"),
        ({}, "outcome"),
    ],
)
async def test_respond_validation(api: Api, body: dict[str, str], field: str) -> None:
    headers = api.sign_in(Role.REFERRER)
    request_id = await _forwarded(api, api.session(headers).account_id)
    response = await api.client.post(f"{BASE}/{request_id}/respond", json=body, headers=headers)
    assert response.status_code == 422 and _error(response)["field"] == field
    assert (await api.env.referral_row(request_id)).status is S.SENT_TO_REFERRER


async def test_concurrent_responses_apply_one(api: Api) -> None:
    headers = api.sign_in(Role.REFERRER)
    request_id = await _forwarded(api, api.session(headers).account_id)
    results = await asyncio.gather(
        *(
            api.client.post(f"{BASE}/{request_id}/respond", json={"outcome": o}, headers=headers)
            for o in ("Referred", "Declined")
        )
    )
    assert sorted(r.status_code for r in results) == [200, 409]
    assert len(await api.env.referral_history(request_id)) == 3


async def test_not_found_is_byte_identical(api: Api) -> None:
    headers = api.sign_in(Role.REFERRER)
    me = api.session(headers).account_id
    unforwarded = await _unforwarded(api, me)
    others = await _forwarded(api, uuid.uuid4())

    for method, suffix, body in [
        ("GET", "", None),
        ("POST", "/respond", {"outcome": "Referred"}),
    ]:
        responses = [
            await api.client.request(method, f"{BASE}/{rid}{suffix}", json=body, headers=headers)
            for rid in (unforwarded, others, uuid.uuid4())
        ]
        assert {r.status_code for r in responses} == {404}
        assert len({r.content for r in responses}) == 1
        assert len({tuple(sorted(r.headers.items())) for r in responses}) == 1
    assert (await api.env.referral_row(others)).status is S.SENT_TO_REFERRER


async def test_history_and_other_role_routes_are_forbidden(api: Api) -> None:
    headers = api.sign_in(Role.REFERRER)
    request_id = await _forwarded(api, api.session(headers).account_id)
    for method, path in [
        ("GET", f"/candidate/referral-requests/{request_id}/history"),
        ("GET", f"/admin/referral-requests/{request_id}"),
        ("GET", "/admin/referral-requests"),
        ("GET", "/candidate/referral-requests"),
        ("POST", f"/admin/referral-requests/{request_id}/decline"),
    ]:
        response = await api.client.request(method, path, headers=headers)
        assert response.status_code == 403, path
        assert "history" not in response.text


async def test_degraded_details_are_marked(api: Api) -> None:
    headers = api.sign_in(Role.REFERRER)
    request_id = await _forwarded(api, api.session(headers).account_id)
    api.env.jobs.unavailable = True
    api.env.candidates.lookup_unavailable = True

    detail = (await api.client.get(f"{BASE}/{request_id}", headers=headers)).json()
    assert detail["job_details_available"] is False and detail["job_title"] is None
    assert detail["candidate_details_available"] is False
    assert detail["candidate_full_name"] is None
    (item,) = (await api.client.get(BASE, headers=headers)).json()["items"]
    assert item["candidate_details_available"] is False and item["status"] == "Sent_To_Referrer"


@pytest.mark.parametrize("role", [Role.CANDIDATE, Role.HL_ADMIN])
async def test_other_roles_are_forbidden(api: Api, role: Role) -> None:
    owner = uuid.uuid4()
    request_id = await _forwarded(api, owner)
    headers = api.sign_in(role, owner)
    for method, path, body in [
        ("GET", BASE, None),
        ("GET", f"{BASE}/{request_id}", None),
        ("POST", f"{BASE}/{request_id}/respond", {"outcome": "Referred"}),
    ]:
        response = await api.client.request(method, path, json=body, headers=headers)
        assert response.status_code == 403, (role, path)
    assert (await api.env.referral_row(request_id)).status is S.SENT_TO_REFERRER
