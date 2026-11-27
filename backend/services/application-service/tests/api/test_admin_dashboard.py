"""The HL_Admin dashboard routes over HTTP (admin-dashboard-and-analytics
2.1, 2.5, 2.7, 2.8, 2.9, 6.2, 7.1-7.4, NFR 2.1, NFR 2.2)."""

import uuid
from typing import Any

import pytest

from app.api.deps import get_dashboard_service
from app.models.enums import ApplicationStatus
from app.schemas.dashboard import ApplicationAttentionItem, ApplicationStatusCounts
from app.services.session import Role, Session
from tests.conftest import Api, requires_db

pytestmark = [pytest.mark.integration, requires_db]

ATTENTION = "/admin/dashboard/attention/applications"
ANALYTICS = "/admin/dashboard/analytics/applications"
S = ApplicationStatus
FORBIDDEN_KEYS = {"email", "phone", "note", "notes", "admin_notes", "write_up", "contact"}


def _keys(value: Any) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in _keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in _keys(v)}
    return set()


async def test_stalled_applications_listed_longest_first_with_names(api: Api) -> None:
    hl = api.sign_in(Role.HL_ADMIN)
    me = api.session(api.sign_in(Role.CANDIDATE))
    api.env.candidates.add_summary(me.account_id, "Dana Haddad")
    job = api.env.jobs.add(title="Data Engineer")
    oldest = await api.env.new_application(me, S.SUBMITTED, S.INTERVIEWING, job_id=job.id)
    api.env.clock.advance(days=1)
    offer = await api.env.new_application(me, S.SUBMITTED, S.INTERVIEWING, S.OFFER)
    api.env.clock.advance(days=1)
    await api.env.new_application(me)  # Interested: nothing to chase
    hired = await api.env.new_application(me, S.SUBMITTED)
    await api.env.override(api.session(hl), hired, S.HIRED)
    api.env.clock.advance(days=1)
    fresh = await api.env.new_application(me, S.SUBMITTED)

    api.env.clock.advance(days=13, hours=23, minutes=59)  # oldest: 16 d, offer: 15 d, fresh: <14
    response = await api.client.get(ATTENTION, headers=hl)

    assert response.status_code == 200, response.text
    body = response.json()
    assert [i["application_id"] for i in body] == [str(oldest), str(offer)]
    first = body[0]
    assert first["status"] == "Interviewing" and first["days"] == 16
    assert first["job_title"] == "Data Engineer" and first["candidate_name"] == "Dana Haddad"
    assert first["job_id"] == str(job.id) and first["candidate_account_id"] == str(me.account_id)
    assert body[1]["status"] == "Offer" and body[1]["days"] == 15

    api.env.clock.advance(minutes=1)  # fresh reaches exactly 14 days
    later = (await api.client.get(ATTENTION, headers=hl)).json()
    assert [i["application_id"] for i in later] == [str(oldest), str(offer), str(fresh)]
    assert later[2]["days"] == 14


async def test_an_updated_application_leaves_the_list(api: Api) -> None:
    hl = api.sign_in(Role.HL_ADMIN)
    me = api.session(api.sign_in(Role.CANDIDATE))
    application_id = await api.env.new_application(me, S.SUBMITTED)
    api.env.clock.advance(days=14)
    assert len((await api.client.get(ATTENTION, headers=hl)).json()) == 1

    await api.env.report(me, application_id, S.INTERVIEWING)  # 2.8

    assert (await api.client.get(ATTENTION, headers=hl)).json() == []
    assert (await api.env.row(application_id)).status is S.INTERVIEWING  # 2.9: read-only


async def test_stale_and_terminal_statuses_are_never_listed(api: Api) -> None:
    hl = api.sign_in(Role.HL_ADMIN)
    admin = api.session(hl)
    me = api.session(api.sign_in(Role.CANDIDATE))
    stale = await api.env.new_application(me, S.SUBMITTED)
    for target in (S.HIRED, S.REJECTED, S.WITHDRAWN, S.DECLINED_BY_CANDIDATE):
        await api.env.override(admin, await api.env.new_application(me, S.SUBMITTED), target)
    api.env.clock.advance(days=60)
    await api.env.sweep().run_once()
    assert (await api.env.row(stale)).status is S.STALE

    assert (await api.client.get(ATTENTION, headers=hl)).json() == []


async def test_names_are_null_when_their_service_is_unavailable(api: Api) -> None:
    hl = api.sign_in(Role.HL_ADMIN)
    me = api.session(api.sign_in(Role.CANDIDATE))
    api.env.candidates.add_summary(me.account_id)
    await api.env.new_application(me, S.SUBMITTED)
    api.env.clock.advance(days=20)
    api.env.jobs.unavailable = True
    api.env.candidates.lookup_unavailable = True

    response = await api.client.get(ATTENTION, headers=hl)

    assert response.status_code == 200
    [item] = response.json()
    assert item["job_title"] is None and item["candidate_name"] is None and item["days"] == 20


async def test_status_counts_split_active_closed_and_stale(api: Api) -> None:
    hl = api.sign_in(Role.HL_ADMIN)
    admin = api.session(hl)
    me = api.session(api.sign_in(Role.CANDIDATE))

    empty = (await api.client.get(ANALYTICS, headers=hl)).json()
    assert empty == {
        "active": {"Interested": 0, "Submitted": 0, "Interviewing": 0, "Offer": 0},
        "closed": {"Hired": 0, "Rejected": 0, "Withdrawn": 0, "Declined_By_Candidate": 0},
        "stale": 0,
    }

    await api.env.new_application(me, S.SUBMITTED)  # becomes Stale below
    api.env.clock.advance(days=60)
    await api.env.sweep().run_once()
    await api.env.new_application(me)
    await api.env.new_application(me)
    await api.env.new_application(me, S.SUBMITTED, S.INTERVIEWING, S.OFFER)
    await api.env.override(admin, await api.env.new_application(me), S.HIRED)
    await api.env.override(admin, await api.env.new_application(me), S.REJECTED)

    response = await api.client.get(ANALYTICS, headers=hl)

    assert response.status_code == 200
    body = response.json()
    assert body["active"] == {"Interested": 2, "Submitted": 0, "Interviewing": 0, "Offer": 1}
    assert body["closed"] == {"Hired": 1, "Rejected": 1, "Withdrawn": 0, "Declined_By_Candidate": 0}
    assert body["stale"] == 1


async def test_responses_carry_no_contact_or_note_keys(api: Api) -> None:
    hl = api.sign_in(Role.HL_ADMIN)
    me = api.session(api.sign_in(Role.CANDIDATE))
    api.env.candidates.add_summary(me.account_id)
    await api.env.new_application(me, S.SUBMITTED)
    api.env.clock.advance(days=30)

    for path in (ATTENTION, ANALYTICS):
        body = (await api.client.get(path, headers=hl)).json()
        assert body
        assert not _keys(body) & FORBIDDEN_KEYS, path
    assert set(ApplicationAttentionItem.model_fields) == {
        "application_id",
        "job_id",
        "candidate_account_id",
        "job_title",
        "candidate_name",
        "status",
        "days",
    }
    assert set(ApplicationStatusCounts.model_fields) == {"active", "closed", "stale"}


class _Spy:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def attention_applications(self, *, session: Session) -> list[ApplicationAttentionItem]:
        self.calls.append("attention")
        return []

    async def status_counts(self, *, session: Session) -> ApplicationStatusCounts:
        self.calls.append("counts")
        return ApplicationStatusCounts(active={}, closed={}, stale=0)


async def test_only_hl_admin_and_no_read_runs_for_anyone_else(api: Api) -> None:
    spy = _Spy()
    api.app.dependency_overrides[get_dashboard_service] = lambda: spy
    callers = {
        "none": ({}, 401),
        "invalid": ({"Authorization": "Bearer nope"}, 401),
        "candidate": (api.sign_in(Role.CANDIDATE), 403),
        "referrer": (api.sign_in(Role.REFERRER), 403),
    }
    for path in (ATTENTION, ANALYTICS):
        for caller, (headers, expected) in callers.items():
            response = await api.client.get(path, headers=headers)
            assert response.status_code == expected, (path, caller, response.text)
    assert spy.calls == []

    hl = api.sign_in(Role.HL_ADMIN)
    assert (await api.client.get(ATTENTION, headers=hl)).status_code == 200
    assert (await api.client.get(ANALYTICS, headers=hl)).status_code == 200
    assert spy.calls == ["attention", "counts"]


async def test_there_is_no_write_route(api: Api) -> None:
    hl = api.sign_in(Role.HL_ADMIN)
    for path in (ATTENTION, ANALYTICS, f"{ATTENTION}/{uuid.uuid4()}"):
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            response = await api.client.request(method, path, headers=hl)
            assert response.status_code in (404, 405), (method, path)
