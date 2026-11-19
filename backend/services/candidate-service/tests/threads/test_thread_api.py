"""The Candidate_Thread HTTP surface (threads 1.3, 4.1 to 4.5, 4.11 to 4.13, 11.6, 17.5,
20.1, 20.2, 20.4 to 20.6, 20.9, 20.10, 20.14), against the ASGI app and a rolled-back
database. Sessions resolve through a stub identity client keyed by bearer token."""

import uuid
from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_identity_client
from app.clients.identity import UnrecognizedRoleError
from app.db.session import get_session
from app.main import create_app
from app.services.session import Session
from tests.conftest import requires_db
from tests.factories import ADMIN, REFERRER, candidate, make_record
from tests.fakes.recording import StubIdentityClient

pytestmark = [pytest.mark.integration, requires_db]

MARKER = "MARKER-a91c"
TOKENS: dict[str, Session] = {
    "admin": ADMIN,
    "cand": candidate("cand-1"),
    "other": candidate("cand-2"),
    "ref": REFERRER,
}


class UnknownRoleIdentity(StubIdentityClient):
    async def resolve_session(self, credentials: str) -> Session:
        if credentials == "weird":
            raise UnrecognizedRoleError("unknown role")
        return await super().resolve_session(credentials)


@pytest.fixture
async def app(db_session: AsyncSession) -> AsyncIterator[tuple[FastAPI, AsyncClient]]:
    application = create_app()

    async def session_override() -> AsyncIterator[AsyncSession]:
        yield db_session

    identity = UnknownRoleIdentity(TOKENS)
    application.dependency_overrides[get_session] = session_override
    application.dependency_overrides[get_identity_client] = lambda: identity
    application.state.test_identity = identity
    async with AsyncClient(
        transport=ASGITransport(app=application), base_url="http://test"
    ) as client:
        yield application, client


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def start(key: str = "k") -> dict[str, str]:
    return {"subject": f"Subject {MARKER}", "body": f"Body {MARKER}", "post_key": key}


async def test_candidate_and_admin_flow(
    app: tuple[FastAPI, AsyncClient], db_session: AsyncSession
) -> None:
    _, client = app
    rid = (await make_record(db_session, account="cand-1")).id
    created = await client.post(
        f"/admin/candidates/{rid}/threads", json=start(), headers=auth("admin")
    )
    assert created.status_code == 201
    body = created.json()
    assert body["message"]["author_label"] == "HL"
    assert body["message"]["author_account_id"] == "admin-1"
    tid = body["thread"]["id"]

    mine = await client.get("/candidates/me/threads", headers=auth("cand"))
    assert mine.status_code == 200 and [t["id"] for t in mine.json()["items"]] == [tid]
    assert "next_page_token" not in mine.json()

    read = await client.get(f"/candidates/me/threads/{tid}", headers=auth("cand"))
    assert read.status_code == 200
    (message,) = read.json()["messages"]
    assert message["author_label"] == "HL" and "author_account_id" not in message
    assert "admin-1" not in read.text

    reply = await client.post(
        f"/candidates/me/threads/{tid}/messages",
        json={"body": "thanks", "post_key": "r1", "author_label": "HL"},
        headers=auth("cand"),
    )
    assert reply.status_code == 201 and reply.json()["author_label"] == "Candidate"
    poll = await client.get(
        f"/admin/candidates/{rid}/threads/{tid}",
        params={"cursor": read.json()["cursor"]},
        headers=auth("admin"),
    )
    assert [m["body"] for m in poll.json()["messages"]] == ["thanks"]


async def test_auth_order_and_role_rules(
    app: tuple[FastAPI, AsyncClient], db_session: AsyncSession
) -> None:
    _, client = app
    rid = (await make_record(db_session, account="cand-1")).id
    tid = (
        await client.post(f"/admin/candidates/{rid}/threads", json=start(), headers=auth("admin"))
    ).json()["thread"]["id"]
    admin_url = f"/admin/candidates/{rid}/threads"
    own_url = "/candidates/me/threads"

    # No session: 401 before anything else, even with an invalid body.
    for url in (admin_url, own_url):
        response = await client.post(url, json={"subject": ""})
        assert response.status_code == 401
    # A Candidate on a record-addressed route, even their own record: 403 (4.5).
    for method, url in [
        ("GET", admin_url),
        ("POST", admin_url),
        ("GET", f"{admin_url}/{tid}"),
        ("POST", f"{admin_url}/{tid}/messages"),
    ]:
        response = await client.request(method, url, json={}, headers=auth("cand"))
        assert response.status_code == 403 and MARKER not in response.text
    # A Referrer and an unrecognized Role are forbidden everywhere (4.2, 4.3).
    for token in ("ref", "weird"):
        for method, url in [
            ("GET", own_url),
            ("POST", own_url),
            ("GET", f"{own_url}/{tid}"),
            ("GET", admin_url),
            ("GET", f"{admin_url}/{tid}"),
        ]:
            response = await client.request(method, url, json={}, headers=auth(token))
            assert response.status_code == 403
            assert response.json()["error"]["code"] == "forbidden"
            assert MARKER not in response.text and tid not in response.text
    # Not found before body validation (20.14), identical for missing and foreign (20.6).
    missing = await client.post(
        f"{own_url}/{uuid.uuid4()}/messages", json={"body": ""}, headers=auth("other")
    )
    foreign = await client.post(
        f"{own_url}/{tid}/messages", json={"body": ""}, headers=auth("other")
    )
    assert missing.status_code == foreign.status_code == 404
    assert missing.json() == foreign.json()
    assert MARKER not in foreign.text and tid not in foreign.text
    gone = await client.post(
        f"/admin/candidates/{uuid.uuid4()}/threads", json={}, headers=auth("admin")
    )
    assert gone.status_code == 404
    # A Candidate naming a record in the body is forbidden (1.3).
    named = await client.post(
        own_url, json={**start("n"), "candidate_record_id": str(rid)}, headers=auth("cand")
    )
    assert named.status_code == 403


async def test_validation_names_fields_without_echoing_input(
    app: tuple[FastAPI, AsyncClient], db_session: AsyncSession
) -> None:
    _, client = app
    await make_record(db_session, account="cand-1")
    response = await client.post(
        "/candidates/me/threads",
        json={"subject": MARKER * 30, "body": " ", "post_key": "k"},
        headers=auth("cand"),
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error" and set(error["fields"]) == {"subject", "body"}
    assert MARKER not in response.text
    no_body = await client.post("/candidates/me/threads", headers=auth("cand"))
    assert no_body.status_code == 422


async def test_messages_and_threads_cannot_change(
    app: tuple[FastAPI, AsyncClient], db_session: AsyncSession
) -> None:
    _, client = app
    rid = (await make_record(db_session, account="cand-1")).id
    created = (
        await client.post(f"/admin/candidates/{rid}/threads", json=start(), headers=auth("admin"))
    ).json()
    tid, mid = created["thread"]["id"], created["message"]["id"]
    for method in ("PUT", "PATCH", "DELETE"):
        for url in (
            f"/admin/candidates/{rid}/threads/{tid}",
            f"/admin/candidates/{rid}/threads/{tid}/messages/{mid}",
        ):
            response = await client.request(
                method, url, json={"candidate_record_id": str(uuid.uuid4())}, headers=auth("admin")
            )
            assert response.status_code == 405
            assert response.json()["error"]["code"] == "operation_not_supported"
        own = await client.request(
            method, f"/candidates/me/threads/{tid}/messages/{mid}", headers=auth("cand")
        )
        assert own.status_code == 405
    read = await client.get(f"/admin/candidates/{rid}/threads/{tid}", headers=auth("admin"))
    assert read.json()["messages"][0]["body"] == f"Body {MARKER}"


async def test_identity_outage_is_dependency_unavailable(
    app: tuple[FastAPI, AsyncClient], db_session: AsyncSession
) -> None:
    application, client = app
    await make_record(db_session, account="cand-1")
    application.state.test_identity.available = False
    response = await client.get("/candidates/me/threads", headers=auth("cand"))
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "dependency_unavailable"
    assert "localhost" not in response.text


async def test_openapi_publishes_every_thread_route_with_separate_views(
    app: tuple[FastAPI, AsyncClient],
) -> None:
    application, _ = app
    spec = application.openapi()
    paths = spec["paths"]
    for path in (
        "/candidates/me/threads",
        "/candidates/me/threads/{thread_id}",
        "/candidates/me/threads/{thread_id}/messages",
        "/admin/candidates/{record_id}/threads",
        "/admin/candidates/{record_id}/threads/{thread_id}",
        "/admin/candidates/{record_id}/threads/{thread_id}/messages",
    ):
        assert path in paths
    assert "requestBody" in paths["/candidates/me/threads"]["post"]
    schemas = spec["components"]["schemas"]
    assert "author_account_id" in schemas["MessageAdmin"]["properties"]
    assert "author_account_id" not in schemas["MessageCandidate"]["properties"]
    assert {"401", "403", "404", "422", "503"} <= set(
        paths["/candidates/me/threads/{thread_id}/messages"]["post"]["responses"]
    )
    assert not any("websocket" in p.lower() for p in paths)
