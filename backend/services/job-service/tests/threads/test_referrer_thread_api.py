"""The Referrer_Thread HTTP surface (threads 7.8, 7.12, 9.1 to 9.4, 9.8, 9.13, 9.14,
11.6, 13.6, 13.8, 17.6, 20.1, 20.4 to 20.6, 20.10, 20.14)."""

import uuid
from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_identity_client
from app.db.session import get_session
from app.main import create_app
from app.models.enums import JobSource
from app.services.session import ApprovalState
from tests.conftest import requires_db
from tests.factories import ADMIN, CANDIDATE, FakeIdentity, make_job, referrer

pytestmark = [pytest.mark.integration, requires_db]

MARKER = "REFMARKER-31"
REF, OTHER, PENDING = referrer(10), referrer(11), referrer(12)


@pytest.fixture
def identity() -> FakeIdentity:
    return FakeIdentity(
        standings={
            REF.account_id: ApprovalState.APPROVED,
            OTHER.account_id: ApprovalState.APPROVED,
            PENDING.account_id: ApprovalState.PENDING_APPROVAL,
        },
        sessions={
            "admin": ADMIN,
            "ref": REF,
            "other": OTHER,
            "pending": PENDING,
            "cand": CANDIDATE,
        },
    )


@pytest.fixture
async def client(db_session: AsyncSession, identity: FakeIdentity) -> AsyncIterator[AsyncClient]:
    app = create_app()

    async def session_override() -> AsyncIterator[AsyncSession]:
        yield db_session

    app.dependency_overrides[get_session] = session_override
    app.dependency_overrides[get_identity_client] = lambda: identity
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def start(key: str = "k") -> dict[str, str]:
    return {"subject": f"S {MARKER}", "body": f"B {MARKER}", "post_key": key}


async def test_referrer_and_admin_flow(client: AsyncClient, db_session: AsyncSession) -> None:
    job_id = (await make_job(db_session, posted_by=REF.account_id)).id
    created = await client.post(
        f"/referrer/jobs/{job_id}/threads", json=start(), headers=auth("ref")
    )
    assert created.status_code == 201
    tid = created.json()["thread"]["id"]
    assert created.json()["message"]["author_label"] == "Referrer"
    assert "author_account_id" not in created.json()["message"]

    reply = await client.post(
        f"/admin/referrer-threads/{tid}/messages",
        json={"body": "Hi from HL", "post_key": "h"},
        headers=auth("admin"),
    )
    assert reply.status_code == 201 and reply.json()["author_account_id"] == str(ADMIN.account_id)
    view = await client.get(f"/referrer/threads/{tid}", headers=auth("ref"))
    assert [m["author_label"] for m in view.json()["messages"]] == ["Referrer", "HL"]
    assert str(ADMIN.account_id) not in view.text
    listed = await client.get(f"/admin/jobs/{job_id}/threads", headers=auth("admin"))
    assert [t["id"] for t in listed.json()["items"]] == [tid]
    events = await client.get(f"/admin/referrer-threads/{tid}/events", headers=auth("admin"))
    assert [e["event_type"] for e in events.json()["items"]] == [
        "Thread_Started",
        "Thread_Message_Posted",
    ]
    assert MARKER not in events.text
    own = await client.get("/referrer/threads", headers=auth("ref"))
    assert [t["id"] for t in own.json()["items"]] == [tid]
    account = await client.post(
        f"/admin/referrers/{REF.account_id}/threads", json=start("a"), headers=auth("admin")
    )
    assert account.status_code == 201
    assert account.json()["thread"]["anchor_type"] == "referrer_account"


async def test_auth_order_roles_and_isolation(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    job_id = (await make_job(db_session, posted_by=REF.account_id)).id
    tid = (
        await client.post(f"/referrer/jobs/{job_id}/threads", json=start(), headers=auth("ref"))
    ).json()["thread"]["id"]
    referrer_urls = [
        ("GET", "/referrer/threads"),
        ("POST", "/referrer/threads"),
        ("GET", f"/referrer/jobs/{job_id}/threads"),
        ("POST", f"/referrer/jobs/{job_id}/threads"),
        ("GET", f"/referrer/threads/{tid}"),
        ("POST", f"/referrer/threads/{tid}/messages"),
    ]
    admin_urls = [
        ("GET", f"/admin/referrer-threads/{tid}"),
        ("GET", f"/admin/referrer-threads/{tid}/events"),
        ("POST", f"/admin/referrer-threads/{tid}/messages"),
        ("GET", f"/admin/jobs/{job_id}/threads"),
    ]
    for method, url in referrer_urls + admin_urls:
        assert (await client.request(method, url, json={})).status_code == 401
        for token in ("cand", "weird"):
            response = await client.request(method, url, json={}, headers=auth(token))
            assert response.status_code == 403, (method, url, token)
            assert MARKER not in response.text and tid not in response.text
    # The owning Referrer may not read events or use HL routes (13.6).
    for method, url in admin_urls:
        assert (await client.request(method, url, json={}, headers=auth("ref"))).status_code == 403
    # Another Referrer: same 404 for a foreign and a missing thread, before validation.
    foreign = await client.post(
        f"/referrer/threads/{tid}/messages", json={"body": ""}, headers=auth("other")
    )
    missing = await client.post(
        f"/referrer/threads/{uuid.uuid4()}/messages", json={"body": ""}, headers=auth("other")
    )
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json() and MARKER not in foreign.text
    for job in (
        job_id,
        (await make_job(db_session, posted_by=ADMIN.account_id, source=JobSource.HL_POSTED)).id,
    ):
        response = await client.post(
            f"/referrer/jobs/{job}/threads", json=start("x"), headers=auth("other")
        )
        assert response.status_code == 404 and response.json() == missing.json()


async def test_non_approved_referrer_is_forbidden_with_page_handled_code(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    response = await client.post("/referrer/threads", json=start(), headers=auth("pending"))
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "referrer_not_approved"
    assert (await client.get("/referrer/threads", headers=auth("pending"))).status_code == 200


async def test_hl_posted_job_is_a_validation_error_for_hl(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    job = await make_job(db_session, posted_by=ADMIN.account_id, source=JobSource.HL_POSTED)
    response = await client.post(
        f"/admin/jobs/{job.id}/threads", json=start(), headers=auth("admin")
    )
    assert response.status_code == 422 and response.json()["error"]["fields"] == ["job_id"]


async def test_participant_fields_and_edits_are_rejected(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    created = await client.post("/referrer/threads", json=start(), headers=auth("ref"))
    tid, mid = created.json()["thread"]["id"], created.json()["message"]["id"]
    named = await client.post(
        f"/referrer/threads/{tid}/messages",
        json={"body": "x", "post_key": "p", "visibility": "hl-only"},
        headers=auth("ref"),
    )
    assert named.status_code == 422 and named.json()["error"]["fields"] == ["visibility"]
    target = await client.post(
        "/referrer/threads",
        json={**start("t"), "referrer_account_id": str(OTHER.account_id)},
        headers=auth("ref"),
    )
    assert target.status_code == 403
    for method in ("PUT", "PATCH", "DELETE"):
        for url, token in [
            (f"/referrer/threads/{tid}/messages/{mid}", "ref"),
            (f"/admin/referrer-threads/{tid}", "admin"),
            (f"/admin/referrer-threads/{tid}/events/{uuid.uuid4()}", "admin"),
        ]:
            response = await client.request(method, url, headers=auth(token))
            assert response.status_code == 405
            assert response.json()["error"]["code"] == "operation_not_supported"


async def test_candidate_browsing_carries_no_thread_data(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    app_paths = (await client.get("/openapi.json")).json()["paths"]
    for path, ops in app_paths.items():
        if path.startswith("/candidate/jobs"):
            for op in ops.values():
                assert "thread" not in str(op.get("responses", {})).lower()


async def test_openapi_publishes_separate_views(client: AsyncClient) -> None:
    spec = (await client.get("/openapi.json")).json()
    for path in (
        "/referrer/threads",
        "/referrer/threads/{thread_id}",
        "/referrer/threads/{thread_id}/messages",
        "/referrer/jobs/{job_id}/threads",
        "/admin/referrers/{account_id}/threads",
        "/admin/jobs/{job_id}/threads",
        "/admin/referrer-threads/{thread_id}",
        "/admin/referrer-threads/{thread_id}/messages",
        "/admin/referrer-threads/{thread_id}/events",
    ):
        assert path in spec["paths"], path
    schemas = spec["components"]["schemas"]
    assert "author_account_id" not in schemas["MessageReferrer"]["properties"]
    assert "author_account_id" in schemas["MessageAdmin"]["properties"]
