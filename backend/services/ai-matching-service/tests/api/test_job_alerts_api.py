"""The job-alert routes over HTTP (job-alerts 2.4).

Requirements 4.1, 4.2, 4.5, 6.1 to 6.3, NFR 2.1: who may call each route, the
bodies, the Stop_Link's neutral answers, and that no route writes another
account's setting.
"""

import json
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_job_alert_setting_service
from app.main import create_app
from app.services.job_alert_settings import JobAlertSettingService
from tests.conftest import requires_db
from tests.fakes import FakeIdentity
from tests.services.test_job_alert_settings import (
    NOW,
    RECORD,
    SECRET,
    Clock,
    add_setting,
    add_snapshot,
    setting,
    token,
)

pytestmark = [pytest.mark.integration, requires_db]

CANDIDATE = {"Authorization": "Bearer candidate-token"}  # account "acc-candidate"
ADMIN = {"Authorization": "Bearer admin-token"}
REFERRER = {"Authorization": "Bearer referrer-token"}
OWN = "/candidate/job-alerts/setting"
STOP = "/job-alerts/stop"
ADMIN_READ = f"/admin/job-alerts/candidates/{RECORD}"


@pytest.fixture
async def client(db_session: AsyncSession) -> AsyncIterator[AsyncClient]:
    app = create_app()
    app.state.identity_client = FakeIdentity()
    clock = Clock()
    app.dependency_overrides[get_job_alert_setting_service] = lambda: JobAlertSettingService(
        db_session, link_secret=SECRET, clock=clock
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        yield http


@pytest.fixture
async def candidate_record(db_session: AsyncSession) -> None:
    await add_snapshot(db_session)
    await db_session.commit()


# --- who may call what (NFR 2.1, 6.3) -----------------------------------------------


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [("GET", OWN, None), ("PUT", OWN, {"enabled": False}), ("GET", ADMIN_READ, None)],
)
async def test_no_token_is_401(
    client: AsyncClient, method: str, path: str, body: dict[str, Any] | None
) -> None:
    response = await client.request(method, path, json=body)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


@pytest.mark.parametrize("headers", [ADMIN, REFERRER], ids=["hl_admin", "referrer"])
async def test_the_own_setting_routes_are_for_candidates_only(
    client: AsyncClient, db_session: AsyncSession, candidate_record: None, headers: dict[str, str]
) -> None:
    for method, body in (("GET", None), ("PUT", {"enabled": False})):
        response = await client.request(method, OWN, json=body, headers=headers)
        assert response.status_code == 403, method
        assert response.json()["error"]["code"] == "forbidden"
    assert await setting(db_session) is None


@pytest.mark.parametrize("headers", [CANDIDATE, REFERRER], ids=["candidate", "referrer"])
async def test_the_admin_read_is_for_hl_admin_only(
    client: AsyncClient, candidate_record: None, headers: dict[str, str]
) -> None:
    response = await client.get(ADMIN_READ, headers=headers)
    assert response.status_code == 403
    assert "enabled" not in response.text


def test_the_routes_are_exactly_these_and_none_writes_another_account() -> None:
    paths = create_app().openapi()["paths"]
    alerts = {path: sorted(methods) for path, methods in paths.items() if "job-alert" in path}
    assert alerts == {
        OWN: ["get", "put"],
        STOP: ["post"],
        "/admin/job-alerts/candidates/{record_id}": ["get"],
    }


# --- the Candidate's own setting (4.1, 4.3) --------------------------------------------


async def test_a_candidate_reads_on_by_default_and_changes_it(
    client: AsyncClient, candidate_record: None
) -> None:
    assert (await client.get(OWN, headers=CANDIDATE)).json() == {"enabled": True}

    response = await client.put(OWN, json={"enabled": False}, headers=CANDIDATE)
    assert response.status_code == 200 and response.json() == {"enabled": False}
    assert (await client.get(OWN, headers=CANDIDATE)).json() == {"enabled": False}


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"enabled": "yes"},
        {"enabled": 0},
        {"enabled": None},
        {"enabled": False, "account_identifier": "acc-someone-else"},
        {"enabled": False, "record_id": "rec-other"},
    ],
)
async def test_a_bad_body_is_refused_and_changes_nothing(
    client: AsyncClient, db_session: AsyncSession, candidate_record: None, body: dict[str, Any]
) -> None:
    response = await client.put(OWN, json=body, headers=CANDIDATE)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert await setting(db_session) is None


async def test_no_candidate_record_yet_is_404(client: AsyncClient) -> None:
    response = await client.put(OWN, json={"enabled": False}, headers=CANDIDATE)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


# --- the Stop_Link (4.2, 4.5) ----------------------------------------------------------


async def test_a_valid_link_stops_alerts_without_a_sign_in(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await add_setting(db_session, enabled=True)
    response = await client.post(STOP, json={"token": token()})
    assert response.status_code == 200 and response.json() == {"result": "stopped"}
    row = await setting(db_session)
    assert row is not None and not row.enabled


async def test_every_bad_link_gets_the_same_neutral_answer(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await add_setting(db_session, enabled=True)
    links = [
        token()[:-3] + "AAA",
        token(now=NOW - timedelta(days=91)),
        token(secret="another-secret"),
        token("acc-nobody"),
        "not-a-token",
        "",
    ]
    bodies = set()
    for link in links:
        response = await client.post(STOP, json={"token": link})
        assert response.status_code == 400, link
        bodies.add(response.text)
    assert bodies == {json.dumps({"result": "invalid"}, separators=(",", ":"))}
    row = await setting(db_session)
    assert row is not None and row.enabled


async def test_fetching_the_link_changes_nothing(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """A mail scanner only fetches; only the page's POST stops alerts."""
    await add_setting(db_session, enabled=True)
    response = await client.get(STOP, params={"token": token()})
    assert response.status_code == 405
    row = await setting(db_session)
    assert row is not None and row.enabled


# --- HL_Admin (6.1, 6.2) -----------------------------------------------------------------


async def test_admin_reads_on_off_and_last_sent(
    client: AsyncClient, db_session: AsyncSession, candidate_record: None
) -> None:
    await add_setting(db_session, enabled=False)
    response = await client.get(ADMIN_READ, headers=ADMIN)
    assert response.status_code == 200
    assert response.json() == {"enabled": False, "last_sent_at": None}


@pytest.mark.parametrize("method", ["PUT", "POST", "PATCH", "DELETE"])
async def test_admin_cannot_change_a_candidates_setting(
    client: AsyncClient, db_session: AsyncSession, candidate_record: None, method: str
) -> None:
    await add_setting(db_session, enabled=True)
    response = await client.request(method, ADMIN_READ, json={"enabled": False}, headers=ADMIN)
    assert response.status_code == 405
    row = await setting(db_session)
    assert row is not None and row.enabled


async def test_admin_read_of_an_unknown_record_is_404(client: AsyncClient) -> None:
    response = await client.get("/admin/job-alerts/candidates/rec-unknown", headers=ADMIN)
    assert response.status_code == 404
