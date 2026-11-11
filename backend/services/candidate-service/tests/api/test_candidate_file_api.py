"""The candidate-file-and-admin-notes HTTP surface against the ASGI app.

A rolled-back database and faked peers; sessions are injected unless a test
exercises authentication itself.
"""

import uuid
from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.candidate_file import get_snapshot_isolation
from app.api.deps import (
    get_ai_matching_client,
    get_current_session,
    get_notifier,
    get_object_store,
    get_recipient_resolver,
)
from app.core.config import get_settings
from app.db.session import get_session
from app.main import create_app
from app.services.errors import AuditUnavailable
from app.services.file_audit import FileViewAuditService
from app.services.session import Session
from tests.conftest import requires_db
from tests.factories import ADMIN, OTHER_ADMIN, REFERRER, candidate, make_record, settings
from tests.fakes.recording import (
    RecordingAiMatching,
    RecordingNotifier,
    RecordingObjectStore,
    StubIdentityClient,
)

pytestmark = [pytest.mark.integration, requires_db]

TOKEN = "internal-test-token"


class Harness:
    def __init__(self, app: FastAPI, client: AsyncClient, db: AsyncSession) -> None:
        self.app = app
        self.client = client
        self.db = db
        self.ai = RecordingAiMatching()
        self.store = RecordingObjectStore()
        self.notifier = RecordingNotifier()

        async def session_override() -> AsyncIterator[AsyncSession]:
            yield db

        app.dependency_overrides[get_session] = session_override
        app.dependency_overrides[get_settings] = lambda: settings(internal_ai_notes_token=TOKEN)
        app.dependency_overrides[get_object_store] = lambda: self.store
        app.dependency_overrides[get_ai_matching_client] = lambda: self.ai
        app.dependency_overrides[get_notifier] = lambda: self.notifier
        app.dependency_overrides[get_recipient_resolver] = lambda: None

    def act_as(self, session: Session | None) -> None:
        if session is None:
            self.app.dependency_overrides.pop(get_current_session, None)
        else:
            self.app.dependency_overrides[get_current_session] = lambda: session


@pytest.fixture
async def h(db_session: AsyncSession) -> AsyncIterator[Harness]:
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        harness = Harness(app, client, db_session)
        # The file is read at REPEATABLE READ; the rolled-back fixture cannot switch.
        app.dependency_overrides[get_snapshot_isolation] = lambda: None
        yield harness


async def test_admin_file_auth_ordering(h: Harness) -> None:
    rid = (await make_record(h.db, account="me")).id
    url = f"/admin/candidates/{rid}/file"
    h.act_as(None)
    assert (await h.client.get(url)).status_code == 401
    for session in (candidate("me"), REFERRER):
        h.act_as(session)
        response = await h.client.get(url)
        assert response.status_code == 403 and response.json()["error"]["code"] == "forbidden"
    h.act_as(ADMIN)
    response = await h.client.get(url)
    assert response.status_code == 200 and response.json()["record"]["id"] == str(rid)
    assert (await h.client.get(f"/admin/candidates/{uuid.uuid4()}/file")).status_code == 404


async def test_notes_over_http(h: Harness) -> None:
    rid = (await make_record(h.db)).id
    base = f"/admin/candidates/{rid}/notes"
    h.act_as(ADMIN)
    missing = await h.client.post(base, json={"body": "x"})
    assert missing.status_code == 422 and missing.json()["error"]["field"] == "tier"
    wrong = await h.client.post(base, json={"tier": "Everyone", "body": "x"})
    assert wrong.status_code == 422 and wrong.json()["error"]["field"] == "tier"
    blank = await h.client.post(base, json={"tier": "AI_Usable", "body": "  "})
    assert blank.status_code == 422 and blank.json()["error"]["field"] == "body"

    created = await h.client.post(base, json={"tier": "Human_Only", "body": "שלום مرحبا"})
    assert created.status_code == 201 and created.json()["tier"] == "Human_Only"
    note_id = created.json()["id"]
    listed = await h.client.get(base)
    assert [n["id"] for n in listed.json()] == [note_id]

    h.act_as(OTHER_ADMIN)
    assert (await h.client.put(f"{base}/{note_id}", json={"body": "x"})).status_code == 403
    assert (await h.client.delete(f"{base}/{note_id}")).status_code == 403
    h.act_as(ADMIN)
    changed = await h.client.put(f"{base}/{note_id}", json={"body": "x", "tier": "AI_Usable"})
    assert changed.status_code == 422 and changed.json()["error"]["field"] == "tier"
    assert (await h.client.put(f"{base}/{note_id}", json={"body": "new"})).json()["body"] == "new"
    assert (await h.client.delete(f"{base}/{note_id}")).status_code == 204

    # A Candidate addressing any note id, existing or not, gets the same 403 (4.9).
    h.act_as(candidate())
    for target in (note_id, str(uuid.uuid4())):
        put = await h.client.put(f"{base}/{target}", json={"body": "x"})
        gone = await h.client.delete(f"{base}/{target}")
        assert put.status_code == gone.status_code == 403
        assert (
            put.json()
            == gone.json()
            == {
                "error": {
                    "code": "forbidden",
                    "message": "You are not allowed to perform this action.",
                }
            }
        )
    assert (await h.client.get(base)).status_code == 403


async def test_audit_log_reads_and_refuses_mutation(h: Harness) -> None:
    rid = (await make_record(h.db)).id
    h.act_as(ADMIN)
    await h.client.get(f"/admin/candidates/{rid}/file")
    await h.client.get(f"/admin/candidates/{rid}/file")
    url = f"/admin/candidates/{rid}/audit-log"
    page = (await h.client.get(url, params={"limit": 1})).json()
    assert len(page["entries"]) == 1 and page["next_cursor"]
    rest = (await h.client.get(url, params={"cursor": page["next_cursor"]})).json()
    assert len(rest["entries"]) == 1 and rest["next_cursor"] is None
    for method in ("PUT", "PATCH", "DELETE"):
        assert (await h.client.request(method, url)).status_code == 405
    h.act_as(candidate())
    assert (await h.client.get(url)).status_code == 403


async def test_audit_failure_withholds_data(h: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    rid = (await make_record(h.db, full_name="Withheld Name")).id

    async def broken(*_: object, **__: object) -> None:
        raise AuditUnavailable()

    monkeypatch.setattr(FileViewAuditService, "record", broken)
    h.act_as(ADMIN)
    response = await h.client.get(f"/admin/candidates/{rid}/file")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "audit_unavailable"
    assert "Withheld Name" not in response.text


async def test_self_file_and_deletion_flow(h: Harness) -> None:
    rid = (await make_record(h.db, account="me")).id
    h.act_as(candidate("me"))
    own = await h.client.get("/candidates/me/file")
    assert own.status_code == 200 and own.json()["profile"]["id"] == str(rid)
    assert "notes" not in own.json()
    created = await h.client.post("/candidates/me/deletion-request")
    assert created.status_code == 201 and created.json()["status"] == "Requested"
    again = await h.client.post("/candidates/me/deletion-request")
    assert again.status_code == 409 and again.json()["error"]["code"] == "deletion_already_open"
    assert (await h.client.get("/candidates/me/file")).json()["deletion_request"]["status"] == (
        "Requested"
    )

    h.act_as(ADMIN)
    assert (await h.client.post("/candidates/me/deletion-request")).status_code == 403
    listed = await h.client.get("/admin/deletion-requests", params={"status": "Requested"})
    [request] = [r for r in listed.json() if r["record_id"] == str(rid)]
    retry = await h.client.post(f"/admin/deletion-requests/{request['id']}/retry")
    assert retry.status_code == 409
    assert retry.json()["error"] == {
        "code": "deletion_not_retryable",
        "message": "The deletion request cannot be retried; it is Requested.",
        "deletion_status": "Requested",
    }
    done = await h.client.post(f"/admin/deletion-requests/{request['id']}/fulfil")
    assert done.status_code == 200 and done.json()["status"] == "Completed"
    tombstone = await h.client.get(f"/admin/candidates/{rid}/erasure-tombstone")
    assert tombstone.status_code == 200 and tombstone.json()["deletion_request_id"] == request["id"]
    assert (await h.client.get(f"/admin/candidates/{rid}/file")).status_code == 404
    assert (await h.client.get(f"/admin/candidates/{rid}/audit-log")).status_code == 200

    h.act_as(candidate("me"))
    assert (await h.client.get("/candidates/me/file")).status_code == 404
    cancel = await h.client.post("/candidates/me/deletion-request/cancel")
    assert cancel.status_code == 404
    assert (await h.client.get(f"/admin/candidates/{rid}/erasure-tombstone")).status_code == 403


async def test_downstream_outage_then_retry_over_http(h: Harness) -> None:
    rid = (await make_record(h.db, account="me")).id
    h.act_as(candidate("me"))
    await h.client.post("/candidates/me/deletion-request")
    h.ai.available = False
    h.act_as(ADMIN)
    [request] = [
        r
        for r in (await h.client.get("/admin/deletion-requests")).json()
        if r["record_id"] == str(rid)
    ]
    pending = await h.client.post(f"/admin/deletion-requests/{request['id']}/fulfil")
    assert pending.json()["status"] == "Completed_Pending_Downstream"
    h.ai.available = True
    done = await h.client.post(f"/admin/deletion-requests/{request['id']}/retry")
    assert done.json()["status"] == "Completed"
    h.act_as(candidate("me"))
    cancel = await h.client.post("/candidates/me/deletion-request/cancel")
    assert cancel.status_code == 404  # the account no longer has a record (13.16)


async def test_internal_ai_notes_contract(h: Harness) -> None:
    rid = (await make_record(h.db)).id
    h.act_as(ADMIN)
    ai = (
        await h.client.post(
            f"/admin/candidates/{rid}/notes", json={"tier": "AI_Usable", "body": "share"}
        )
    ).json()
    human = (
        await h.client.post(
            f"/admin/candidates/{rid}/notes", json={"tier": "Human_Only", "body": "HUMAN-ONLY"}
        )
    ).json()
    h.act_as(None)
    url = f"/internal/candidates/{rid}/ai-notes"
    ok = await h.client.get(url, headers={"X-Internal-Credential": TOKEN})
    assert ok.status_code == 200
    assert [n["note_id"] for n in ok.json()["notes"]] == [ai["id"]]
    assert set(ok.json()["notes"][0]) == {"note_id", "body", "created_at", "updated_at"}
    assert "HUMAN-ONLY" not in ok.text
    assert (await h.client.get(url)).status_code == 401
    bearer = await h.client.get(url, headers={"Authorization": "Bearer user-token"})
    assert bearer.status_code == 403
    wrong = await h.client.get(url, headers={"X-Internal-Credential": "nope"})
    assert wrong.status_code == 401
    by_id = f"/internal/ai-notes/{human['id']}"
    unknown = f"/internal/ai-notes/{uuid.uuid4()}"
    hidden = await h.client.get(by_id, headers={"X-Internal-Credential": TOKEN})
    missing = await h.client.get(unknown, headers={"X-Internal-Credential": TOKEN})
    assert hidden.status_code == missing.status_code == 404 and hidden.json() == missing.json()


async def test_identity_outage_returns_no_data(h: Harness) -> None:
    rid = (await make_record(h.db, full_name="Hidden")).id
    h.act_as(None)
    h.app.state.identity_client = StubIdentityClient(available=False)
    response = await h.client.get(
        f"/admin/candidates/{rid}/file", headers={"Authorization": "Bearer t"}
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "dependency_unavailable"
    assert "Hidden" not in response.text
