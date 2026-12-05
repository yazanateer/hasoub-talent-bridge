"""The HL_Admin referral routes over HTTP (referral-requests 4.3, 6, 7)."""

import uuid
from datetime import timedelta
from typing import Any

import pytest
from httpx import Response

from app.models.enums import ReferralStatus
from app.services.session import Role
from tests.conftest import Api, requires_db
from tests.fakes import START, candidate, referrer

pytestmark = [pytest.mark.integration, requires_db]

BASE = "/admin/referral-requests"
S = ReferralStatus


def _error(response: Response) -> dict[str, Any]:
    error: dict[str, Any] = response.json()["error"]
    return error


async def _seed(
    api: Api, *, owner: uuid.UUID | None = None, name: str = "Dana Haddad"
) -> uuid.UUID:
    """A Requested request by a fresh Candidate known to the candidate lookup."""
    applicant = candidate()
    api.env.candidates.add_summary(applicant.account_id, name)
    job = api.env.jobs.add_referral(posted_by=owner)
    return (await api.env.request_referral(applicant, job.id)).id


async def test_list_shape_counts_and_enrichment(api: Api) -> None:
    headers = api.sign_in(Role.HL_ADMIN)
    ids = []
    for i in range(3):
        ids.append(await _seed(api, name=f"Candidate {i}"))
        api.env.clock.advance(minutes=1)
    await api.env.set_referral_status(ids[0], S.DECLINED)
    api.env.jobs.batch_calls.clear()
    api.env.candidates.lookup_calls.clear()

    page = (await api.client.get(BASE, headers=headers)).json()

    assert page["total_count"] == 3 and page["requested_count"] == 2
    assert [i["id"] for i in page["items"]] == [str(x) for x in reversed(ids)]
    item = page["items"][0]
    assert set(item) == {
        "id",
        "job_id",
        "candidate_account_id",
        "status",
        "created_at",
        "status_changed_at",
        "job_title",
        "job_company_name",
        "job_details_available",
        "candidate_full_name",
        "candidate_details_available",
    }
    assert item["candidate_full_name"] == "Candidate 2"
    assert item["job_details_available"] and item["candidate_details_available"]
    # One batched call per contract per page (6.7).
    assert len(api.env.jobs.batch_calls) == 1 and len(api.env.candidates.lookup_calls) == 1


async def test_filters_alone_and_combined(api: Api) -> None:
    headers = api.sign_in(Role.HL_ADMIN)
    first = await _seed(api)
    api.env.clock.advance(days=1)
    second = await _seed(api)
    api.env.clock.advance(days=1)
    third = await _seed(api)
    await api.env.set_referral_status(third, S.DECLINED)
    rows = {r.id: r for r in await api.env.referral_rows()}

    async def ids(**params: str) -> list[str]:
        response = await api.client.get(BASE, params=params, headers=headers)
        assert response.status_code == 200, response.text
        return sorted(i["id"] for i in response.json()["items"])

    assert await ids() == sorted(str(x) for x in (first, second, third))
    assert await ids(status="Declined") == [str(third)]
    assert await ids(job_id=str(rows[second].job_id)) == [str(second)]
    assert await ids(candidate_account_id=str(rows[first].candidate_account_id)) == [str(first)]
    day2 = START + timedelta(days=1)
    # Inclusive at both ends.
    assert await ids(created_from=day2.isoformat(), created_to=day2.isoformat()) == [str(second)]
    assert await ids(created_from=day2.isoformat()) == sorted([str(second), str(third)])
    assert await ids(created_to=day2.isoformat(), status="Requested") == sorted(
        [str(first), str(second)]
    )
    assert await ids(status="Declined", job_id=str(rows[first].job_id)) == []

    empty = (await api.client.get(BASE, params={"status": "Referred"}, headers=headers)).json()
    assert empty == {"items": [], "next_cursor": None, "total_count": 0, "requested_count": 0}


@pytest.mark.parametrize(
    ("params", "field"),
    [
        ({"status": "With_HL"}, "status"),
        ({"job_id": "nope"}, "job_id"),
        ({"candidate_account_id": "nope"}, "candidate_account_id"),
        (
            {"created_from": "2026-02-01T00:00:00Z", "created_to": "2026-01-01T00:00:00Z"},
            "created_from",
        ),
        ({"limit": 0}, "limit"),
        ({"limit": 101}, "limit"),
        ({"cursor": "%%%"}, "cursor"),
    ],
)
async def test_bad_list_parameters(api: Api, params: dict[str, str | int], field: str) -> None:
    await _seed(api)
    response = await api.client.get(BASE, params=params, headers=api.sign_in(Role.HL_ADMIN))
    assert response.status_code == 422
    assert _error(response)["field"] == field
    assert "items" not in response.json()


async def test_paging(api: Api) -> None:
    headers = api.sign_in(Role.HL_ADMIN)
    for _ in range(5):
        await _seed(api)
        api.env.clock.advance(seconds=1)
    seen: list[str] = []
    cursor: str | None = None
    while True:
        params: dict[str, str | int] = {"limit": 2}
        if cursor:
            params["cursor"] = cursor
        page = (await api.client.get(BASE, params=params, headers=headers)).json()
        assert page["total_count"] == 5
        seen += [i["id"] for i in page["items"]]
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert len(seen) == len(set(seen)) == 5


async def test_degraded_rows_keep_their_fields_and_history(api: Api) -> None:
    headers = api.sign_in(Role.HL_ADMIN)
    request_id = await _seed(api)
    api.env.jobs.unavailable = True

    page = (await api.client.get(BASE, headers=headers)).json()
    (item,) = page["items"]
    assert item["job_details_available"] is False and item["job_title"] is None
    assert item["candidate_details_available"] is True

    api.env.jobs.unavailable = False
    api.env.candidates.lookup_unavailable = True
    detail = (await api.client.get(f"{BASE}/{request_id}", headers=headers)).json()
    assert detail["job_details_available"] is True
    assert detail["candidate_details_available"] is False
    assert detail["candidate_full_name"] is None and detail["candidate_record_id"] is None
    assert len(detail["history"]) == 1

    # A candidate the lookup does not know is marked the same way.
    api.env.candidates.lookup_unavailable = False
    api.env.candidates.summaries.clear()
    detail = (await api.client.get(f"{BASE}/{request_id}", headers=headers)).json()
    assert detail["candidate_details_available"] is False


async def test_detail_has_context_and_full_history(api: Api) -> None:
    headers = api.sign_in(Role.HL_ADMIN)
    owner = uuid.uuid4()
    request_id = await _seed(api, owner=owner)
    api.env.clock.advance(minutes=1)
    forwarded = await api.client.post(f"{BASE}/{request_id}/forward", headers=headers)
    assert forwarded.status_code == 200, forwarded.text
    api.env.clock.advance(minutes=1)
    await api.env.transition(referrer(owner), request_id, S.REFERRED)

    detail = (await api.client.get(f"{BASE}/{request_id}", headers=headers)).json()

    assert detail["status"] == "Referred"
    assert detail["job_is_open"] is True and detail["job_source"] == "Referral"
    assert detail["candidate_full_name"] == "Dana Haddad"
    assert detail["candidate_lifecycle_state"] == "Approved_Active"
    assert detail["owning_referrer_account_id"] == str(owner)
    history = detail["history"]
    assert [(h["from_status"], h["to_status"], h["actor_kind"]) for h in history] == [
        (None, "Requested", "Candidate"),
        ("Requested", "Sent_To_Referrer", "HL_Admin"),
        ("Sent_To_Referrer", "Referred", "Referrer"),
    ]
    assert history[1]["actor_account_id"] == str(api.session(headers).account_id)
    assert history[2]["actor_account_id"] == str(owner)
    stamps = [h["created_at"] for h in history]
    assert stamps == sorted(stamps)
    for forbidden in ("note", "assessment", "score", "write_up", "application_link"):
        assert forbidden not in str(detail).lower()


async def test_forward_and_decline_success(api: Api) -> None:
    headers = api.sign_in(Role.HL_ADMIN)
    owner = uuid.uuid4()
    forwarded_id = await _seed(api, owner=owner)
    declined_id = await _seed(api)

    forwarded = await api.client.post(f"{BASE}/{forwarded_id}/forward", json={}, headers=headers)
    assert forwarded.status_code == 200
    assert forwarded.json()["status"] == "Sent_To_Referrer"
    assert forwarded.json()["owning_referrer_account_id"] == str(owner)
    assert len(forwarded.json()["history"]) == 2

    declined = await api.client.post(f"{BASE}/{declined_id}/decline", headers=headers)
    assert declined.status_code == 200 and declined.json()["status"] == "Declined"

    recalled = await api.client.post(f"{BASE}/{forwarded_id}/decline", headers=headers)
    assert recalled.status_code == 200
    assert recalled.json()["status"] == "Declined"
    assert recalled.json()["owning_referrer_account_id"] == str(owner)


async def test_forward_and_decline_rejections(api: Api) -> None:
    headers = api.sign_in(Role.HL_ADMIN)
    request_id = await _seed(api)
    row = await api.env.referral_row(request_id)

    missing = await api.client.post(f"{BASE}/{uuid.uuid4()}/forward", headers=headers)
    assert missing.status_code == 404

    extra = await api.client.post(
        f"{BASE}/{request_id}/forward", json={"referrer_id": str(uuid.uuid4())}, headers=headers
    )
    assert extra.status_code == 422 and _error(extra)["field"] == "referrer_id"
    extra = await api.client.post(
        f"{BASE}/{request_id}/decline", json={"reason": "x"}, headers=headers
    )
    assert extra.status_code == 422 and _error(extra)["field"] == "reason"

    api.env.jobs.set_open(row.job_id, False)
    closed = await api.client.post(f"{BASE}/{request_id}/forward", headers=headers)
    assert closed.status_code == 409 and _error(closed)["code"] == "job_not_open"
    api.env.jobs.set_open(row.job_id, True)
    api.env.jobs.set_source(row.job_id, "HL_Posted")
    hl = await api.client.post(f"{BASE}/{request_id}/forward", headers=headers)
    assert hl.status_code == 409 and _error(hl)["code"] == "job_not_referral"
    api.env.jobs.unavailable = True
    down = await api.client.post(f"{BASE}/{request_id}/forward", headers=headers)
    assert down.status_code == 503 and _error(down)["code"] == "dependency_unavailable"
    assert (await api.env.referral_row(request_id)).status is S.REQUESTED
    assert len(await api.env.referral_history(request_id)) == 1

    api.env.jobs.unavailable = False
    await api.client.post(f"{BASE}/{request_id}/decline", headers=headers)
    for action in ("forward", "decline"):
        again = await api.client.post(f"{BASE}/{request_id}/{action}", headers=headers)
        assert again.status_code == 409
        assert _error(again)["code"] == "transition_not_permitted"
        assert _error(again)["current_status"] == "Declined"
    assert len(await api.env.referral_history(request_id)) == 2


@pytest.mark.parametrize("role", [Role.CANDIDATE, Role.REFERRER])
async def test_non_admin_roles_are_forbidden(api: Api, role: Role) -> None:
    request_id = await _seed(api)
    headers = api.sign_in(role)
    for method, path in [
        ("GET", BASE),
        ("GET", f"{BASE}/{request_id}"),
        ("POST", f"{BASE}/{request_id}/forward"),
        ("POST", f"{BASE}/{request_id}/decline"),
    ]:
        response = await api.client.request(method, path, headers=headers)
        assert response.status_code == 403, (method, path)
        assert _error(response)["code"] == "forbidden"
    assert (await api.env.referral_row(request_id)).status is S.REQUESTED
    assert len(await api.env.referral_history(request_id)) == 1
