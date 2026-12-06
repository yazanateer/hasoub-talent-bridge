"""Authorization across every referral endpoint (referral-requests 10; 11.7, 13.5).

401 precedes 403, which precedes any row lookup; the router role check and the
service row filter each hold on their own; identity outages fail closed; and a
changed Role or Owning_Referrer applies on the very next request.
"""

import uuid
from typing import Any

import pytest
from sqlalchemy import update

from app.api.deps import get_referral_request_service
from app.clients.candidate import LifecycleState, NoRecord
from app.clients.identity import (
    IdentityUnauthenticatedError,
    IdentityUnavailableError,
    UnrecognizedRoleError,
)
from app.models.enums import ReferralStatus
from app.models.referral_request import ReferralRequest
from app.services.errors import Forbidden, NotFound
from app.services.referral_requests import ReferralAdminFilters
from app.services.session import Role, Session
from tests.conftest import Api, Env, requires_db
from tests.fakes import admin, candidate, referrer

pytestmark = [pytest.mark.integration, requires_db]

S = ReferralStatus
Route = tuple[str, str, dict[str, Any] | None, Role]


def _routes(request_id: uuid.UUID, job_id: uuid.UUID) -> list[Route]:
    return [
        (
            "POST",
            "/candidate/referral-requests",
            {"job_id": str(job_id), "consent_acknowledgement": True},
            Role.CANDIDATE,
        ),
        ("GET", "/candidate/referral-requests", None, Role.CANDIDATE),
        ("GET", f"/candidate/referral-requests/by-job/{job_id}", None, Role.CANDIDATE),
        ("GET", f"/candidate/referral-requests/{request_id}", None, Role.CANDIDATE),
        ("GET", f"/candidate/referral-requests/{request_id}/history", None, Role.CANDIDATE),
        ("GET", "/admin/referral-requests", None, Role.HL_ADMIN),
        ("GET", f"/admin/referral-requests/{request_id}", None, Role.HL_ADMIN),
        ("POST", f"/admin/referral-requests/{request_id}/forward", None, Role.HL_ADMIN),
        ("POST", f"/admin/referral-requests/{request_id}/decline", None, Role.HL_ADMIN),
        ("GET", "/referrer/referral-requests", None, Role.REFERRER),
        ("GET", f"/referrer/referral-requests/{request_id}", None, Role.REFERRER),
        (
            "POST",
            f"/referrer/referral-requests/{request_id}/respond",
            {"outcome": "Referred"},
            Role.REFERRER,
        ),
    ]


async def test_401_then_403_before_any_row_lookup(api: Api) -> None:
    """Every endpoint, every caller kind; ids that do not exist, so a 404 would mean a
    row lookup happened before the Role check."""
    api.env.identity.sessions["disabled"] = IdentityUnauthenticatedError("disabled")
    api.env.identity.sessions["alien"] = UnrecognizedRoleError("alien")
    callers: dict[str, dict[str, str]] = {
        "none": {},
        "invalid": {"Authorization": "Bearer nope"},
        "disabled": {"Authorization": "Bearer disabled"},
        "alien": {"Authorization": "Bearer alien"},
        **{role.value: api.sign_in(role) for role in Role},
    }
    for method, path, body, allowed in _routes(uuid.uuid4(), uuid.uuid4()):
        for caller, headers in callers.items():
            if caller == allowed.value:
                continue
            response = await api.client.request(method, path, json=body, headers=headers)
            expected = 401 if caller in ("none", "invalid", "disabled") else 403
            assert response.status_code == expected, (method, path, caller, response.text)
            if expected == 401:
                assert response.headers["WWW-Authenticate"] == "Bearer"
    assert not await api.env.referral_rows()
    assert api.env.jobs.get_job_calls == [] and api.env.jobs.batch_calls == []


async def test_only_the_permitted_role_reaches_the_service(api: Api) -> None:
    """The router check alone: a service that fails if built proves the 403 came first."""

    def explode() -> None:
        raise AssertionError("the service must not be built for a forbidden caller")

    api.app.dependency_overrides[get_referral_request_service] = explode
    for method, path, body, allowed in _routes(uuid.uuid4(), uuid.uuid4()):
        for role in Role:
            if role is allowed:
                continue
            response = await api.client.request(method, path, json=body, headers=api.sign_in(role))
            assert response.status_code == 403, (method, path, role)


@pytest.mark.parametrize("role", [Role.CANDIDATE, Role.REFERRER])
async def test_service_role_check_holds_without_the_router(env: Env, role: Role) -> None:
    """The service rejects a wrong Role by itself (10.1), so dropping the router check
    alone would not let anyone else forward or decline for HL."""
    owner = uuid.uuid4()
    job = env.jobs.add_referral(posted_by=owner)
    request = await env.request_referral(candidate(), job.id)
    session = Session(account_id=owner, role=role)
    for call in (
        lambda s: s.forward(session, request.id),
        lambda s: s.decline_admin(session, request.id),
        lambda s: s.list_admin(session, ReferralAdminFilters(), None, 20),
        lambda s: s.get_admin(session, request.id),
    ):
        with pytest.raises(Forbidden):
            await env.referrals(call)
    with pytest.raises(Forbidden):
        await env.referrals(lambda s: s.list_own(admin(), None, 20))
    with pytest.raises(Forbidden):
        await env.referrals(lambda s: s.list_referrer(candidate(), None, None, 20))
    assert (await env.referral_row(request.id)).status is S.REQUESTED


async def test_service_row_filter_holds_without_the_router(env: Env) -> None:
    """A caller with the right Role but outside the row scope is NotFound at the
    service, so dropping the service filter alone would fail this test (10.1)."""
    owner = uuid.uuid4()
    job = env.jobs.add_referral(posted_by=owner)
    request = await env.request_referral(candidate(), job.id)
    other_candidate = candidate()
    for call in (
        lambda s: s.get_own(other_candidate, request.id),
        lambda s: s.own_history(other_candidate, request.id),
        lambda s: s.get_own_for_job(other_candidate, job.id),
        # Unforwarded: not yet in the Owning_Referrer's scope either (7.2).
        lambda s: s.get_referrer(referrer(owner), request.id),
    ):
        with pytest.raises(NotFound):
            await env.referrals(call)
    await env.referrals(lambda s: s.forward(admin(), request.id))
    with pytest.raises(NotFound):
        await env.referrals(lambda s: s.get_referrer(referrer(), request.id))
    with pytest.raises(NotFound):
        await env.referrals(lambda s: s.respond(referrer(), request.id, S.REFERRED))
    page = await env.referrals(lambda s: s.list_own(other_candidate, None, 20))
    assert page.total_count == 0
    assert (await env.referrals(lambda s: s.list_referrer(referrer(), None, None, 20))).items == []


async def test_identity_unavailable_fails_closed(api: Api) -> None:
    token = "flaky"
    api.env.identity.sessions[token] = IdentityUnavailableError("identity-service request failed")
    request_id = (await api.env.request_referral(candidate(), api.env.jobs.add_referral().id)).id
    for method, path, body, _ in _routes(request_id, uuid.uuid4()):
        response = await api.client.request(
            method, path, json=body, headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 503, (method, path)
        error = response.json()["error"]
        assert error["code"] == "dependency_unavailable"
        assert set(response.json()) == {"error"}
        assert str(request_id) not in response.text
    row = await api.env.referral_row(request_id)
    assert row.status is S.REQUESTED


async def test_role_change_applies_on_the_next_request(api: Api) -> None:
    account = uuid.uuid4()
    headers = api.sign_in(Role.CANDIDATE, account)
    job = api.env.jobs.add_referral()
    created = await api.client.post(
        "/candidate/referral-requests",
        json={"job_id": str(job.id), "consent_acknowledgement": True},
        headers=headers,
    )
    assert created.status_code == 201
    token = headers["Authorization"].removeprefix("Bearer ")

    # identity-service now reports a different Role for the same token.
    api.env.identity.sessions[token] = Session(account_id=account, role=Role.REFERRER)
    response = await api.client.get("/candidate/referral-requests", headers=headers)
    assert response.status_code == 403


async def test_changed_owning_referrer_applies_on_the_next_request(api: Api) -> None:
    owner = uuid.uuid4()
    headers = api.sign_in(Role.REFERRER, owner)
    job = api.env.jobs.add_referral(posted_by=owner)
    request = await api.env.request_referral(candidate(), job.id)
    await api.env.referrals(lambda s: s.forward(admin(), request.id))
    path = f"/referrer/referral-requests/{request.id}"
    assert (await api.client.get(path, headers=headers)).status_code == 200

    async with api.env.sessionmaker() as db:
        await db.execute(
            update(ReferralRequest)
            .where(ReferralRequest.id == request.id)
            .values(owning_referrer_account_id=uuid.uuid4())
        )
        await db.commit()

    assert (await api.client.get(path, headers=headers)).status_code == 404
    response = await api.client.post(
        f"{path}/respond", json={"outcome": "Referred"}, headers=headers
    )
    assert response.status_code == 404


async def test_body_cannot_supply_owner_role_or_status(api: Api) -> None:
    headers = api.sign_in(Role.HL_ADMIN)
    request = await api.env.request_referral(candidate(), api.env.jobs.add_referral().id)
    for field, value in [
        ("owning_referrer_account_id", str(uuid.uuid4())),
        ("role", "Referrer"),
        ("status", "Referred"),
        ("actor_account_id", str(uuid.uuid4())),
    ]:
        response = await api.client.post(
            f"/admin/referral-requests/{request.id}/forward", json={field: value}, headers=headers
        )
        assert response.status_code == 422 and response.json()["error"]["field"] == field
    assert (await api.env.referral_row(request.id)).status is S.REQUESTED


# --- approval gate on referral requests (public-job-board-cv-match 9.5, 9.6, 10.3, 15.6) ---


def _create_body(job_id: uuid.UUID) -> dict[str, Any]:
    return {"job_id": str(job_id), "consent_acknowledgement": True}


async def test_referral_request_without_a_session_is_rejected_before_any_lookup(api: Api) -> None:
    job = api.env.jobs.add_referral()
    for headers in ({}, {"Authorization": "Bearer nope"}):
        response = await api.client.post(
            "/candidate/referral-requests", json=_create_body(job.id), headers=headers
        )
        assert response.status_code == 401
    assert api.env.candidates.lifecycle_calls == []
    assert api.env.jobs.get_job_calls == []
    assert not await api.env.referral_rows() and not await api.env.referral_history()


@pytest.mark.parametrize(
    "lifecycle",
    [
        LifecycleState("Registered"),
        LifecycleState("Under_Review"),
        LifecycleState("One_on_One_Scheduled"),
        LifecycleState("Placed"),
        LifecycleState("Declined"),
        NoRecord(),
    ],
    ids=lambda v: getattr(v, "value", "no_record"),
)
async def test_unapproved_or_missing_candidate_cannot_request_and_nothing_changes(
    api: Api, lifecycle: LifecycleState | NoRecord
) -> None:
    headers = api.sign_in(Role.CANDIDATE)
    me = api.session(headers)
    existing = await api.env.request_referral(me, api.env.jobs.add_referral().id)
    before = await api.env.referral_row(existing.id)
    rows_before = len(await api.env.referral_rows())
    history_before = len(await api.env.referral_history())

    api.env.candidates.lifecycle = lifecycle
    response = await api.client.post(
        "/candidate/referral-requests",
        json=_create_body(api.env.jobs.add_referral().id),
        headers=headers,
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "referral_not_available"
    assert len(await api.env.referral_rows()) == rows_before
    assert len(await api.env.referral_history()) == history_before
    after = await api.env.referral_row(existing.id)
    assert (after.status, after.status_changed_at) == (before.status, before.status_changed_at)


@pytest.mark.parametrize("band", ["Recommended_70_plus", "Possible_fit_50_69", "Stretch_under_50"])
async def test_approved_candidate_can_request_at_any_match_band(api: Api, band: str) -> None:
    """The request contract carries no score, so no band can gate it (15.6)."""
    headers = api.sign_in(Role.CANDIDATE)
    job = api.env.jobs.add_referral(title=band)

    scored = await api.client.post(
        "/candidate/referral-requests",
        json={**_create_body(job.id), "match_score": 10},
        headers=headers,
    )
    assert scored.status_code == 422
    assert not await api.env.referral_rows()

    response = await api.client.post(
        "/candidate/referral-requests", json=_create_body(job.id), headers=headers
    )
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "Requested"
    assert api.env.candidates.lookup_calls == [] and api.env.candidates.summary_calls == []
