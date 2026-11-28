"""Privacy, AI-path and service-boundary invariants of candidate-service threads
(threads 4.10, 5.5, 5.7, 17.1, 17.3 to 17.11, 19.2 to 19.5, 19.12, 19.15, 25.5, 25.9).

1. Enumeration: every outbound client method and every internal endpoint is
   listed here, and the test fails when one is added without being covered (17.9).
2. Marker flow: a full HL <-> Candidate flow through the real HTTP clients over a
   capturing transport (no peer runs) and real commits. A unique marker in a
   Thread_Subject and a Message body never reaches an ai-matching-service or
   identity-service request, an internal-endpoint response, a log record, a
   timeline entry, an audit entry or a Delivery_Record (17.1, 17.3 to 17.5, 17.8),
   no Admin_Note body reaches any response to the Candidate (17.7, 17.10), and a
   Referrer receives no Candidate_Thread data (17.6).
3. Static checks: no other service's code or database, identity-service only
   through app/clients, and thread modules never touch the AI client (19.2 to 19.5).
"""

import ast
import inspect
import logging
import os
import re
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from shared.email.engine import DeliveryEngine
from shared.email.interface import OutcomeKind, SendOutcome
from shared.email.messages import RenderedMessage
from shared.email.templates import TemplateRenderer
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.candidate_file import get_snapshot_isolation
from app.api.deps import get_ai_matching_client, get_identity_client
from app.clients.ai_matching import HttpAiMatchingClient
from app.clients.identity import HttpIdentityClient
from app.core.config import get_settings
from app.db.session import get_session
from app.main import create_app
from app.models.ai_usable_note import AiUsableNote
from app.models.candidate_record import CandidateRecord
from app.models.candidate_thread import CandidateThread, CandidateThreadMessage
from app.models.candidate_timeline import CandidateTimelineEntry
from app.models.email_delivery import EmailDeliveryRecord
from app.models.file_view_audit import FileViewAuditEntry
from app.models.human_only_note import HumanOnlyNote
from app.models.thread_notification import ThreadNotificationState
from app.services.email_delivery import SqlDeliveryStore
from app.services.thread_email import EmailThreadNotifier
from app.services.thread_notifications import ThreadNotificationPolicy
from tests.conftest import requires_db
from tests.factories import make_record, settings

APP_DIR = Path(__file__).resolve().parents[2] / "app"
SUBJECT_MARKER = "CSUBJ-MARKER-41aa"
BODY_MARKER = "CBODY-MARKER-77bb"
NOTE_MARKER = "CNOTE-MARKER-90cc"
THREAD_MARKERS = (SUBJECT_MARKER, BODY_MARKER)
AI_NOTES_TOKEN = "privacy-test-ai-notes-token"

OUTBOUND = {
    "HttpIdentityClient.resolve_session": "exercised by the marker flow (bearer only)",
    "HttpIdentityClient.get_recipient": "address lookup by account id; no thread data",
    "HttpIdentityClient.get_contact": "exercised by the marker flow (account id only)",
    "HttpIdentityClient.list_hl_recipients": "exercised by the marker flow (no body)",
    "HttpAiMatchingClient.request_parse": "CV ids only; asserted empty during the flow",
    "HttpAiMatchingClient.get_structured_extraction": "CV id only; asserted empty",
    "HttpAiMatchingClient.notify_profile_confirmed": "ids only; asserted empty",
    "HttpAiMatchingClient.erase_artifacts": "CV ids only; asserted empty",
}
INTERNAL_ROUTES = {
    ("POST", "/internal/cv-versions/{version_id}/parse-status"): "write-only, 204",
    ("GET", "/internal/candidates/{record_id}/ai-notes"): "read in the flow",
    ("GET", "/internal/ai-notes/{note_id}"): "read in the flow",
    ("GET", "/internal/matching/profiles"): "read in the flow",
    ("GET", "/internal/matching/profiles/{record_id}"): "read in the flow",
    ("POST", "/internal/matching/timeline-events"): "write-only, 204",
    ("POST", "/internal/v1/applications/candidates/lookup"): "read in the flow",
    ("POST", "/internal/v1/applications/placements"): "state change; returns no thread data",
}
# Modules that implement threads: none may reach the AI client (17.4).
THREAD_MODULES = (
    "api/my_threads.py",
    "api/candidate_threads.py",
    "api/thread_common.py",
    "services/threads.py",
    "services/thread_cursor.py",
    "services/thread_hooks.py",
    "services/thread_notifications.py",
    "services/thread_email.py",
    "schemas/thread.py",
    "models/candidate_thread.py",
    "models/thread_notification.py",
    "worker/digest_dispatcher.py",
)
IDENTITY_PATHS = ("/auth/me", "/internal/v1/hl-recipients", "/internal/accounts", "/accounts/")


def _public_async_methods(cls: type) -> set[str]:
    return {
        f"{cls.__name__}.{name}"
        for name, _ in inspect.getmembers(cls, inspect.iscoroutinefunction)
        if not name.startswith("_") and name != "aclose"
    }


def test_every_outbound_call_is_enumerated() -> None:
    found = _public_async_methods(HttpIdentityClient) | _public_async_methods(HttpAiMatchingClient)
    assert found == set(OUTBOUND), "cover the new outbound call in this privacy suite"
    clients = {p.name for p in (APP_DIR / "clients").glob("*.py")} - {"__init__.py"}
    # application_activity.py (admin-dashboard-and-analytics) sends account ids only,
    # never thread content: see tests/clients/test_application_activity.py.
    assert clients == {"identity.py", "ai_matching.py", "application_activity.py"}


def test_every_internal_endpoint_is_enumerated() -> None:
    app = create_app()
    routes = {
        (method.upper(), path)
        for path, operations in app.openapi()["paths"].items()
        if path.startswith("/internal")
        for method in operations
    }
    assert routes == set(INTERNAL_ROUTES), "cover the new internal endpoint here"


def _imports(tree: ast.AST) -> list[str]:
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            names.append(node.module)
        elif isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
    return names


def _code_strings(tree: ast.AST) -> list[str]:
    docstrings: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                docstrings.add(id(body[0].value))
    return [
        n.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstrings
    ]


def test_service_boundaries_hold() -> None:
    for path in sorted(APP_DIR.rglob("*.py")):
        tree = ast.parse(path.read_text())
        imports = _imports(tree)
        strings = _code_strings(tree)
        for module in imports:
            assert not module.startswith(("services", "backend")), (path, module)
        assert not any(
            re.search(r"5432/(job|identity|application|ai_matching)\b", s) for s in strings
        ), path
        if path.parent.name != "clients":
            assert "httpx" not in imports, f"outbound HTTP outside app/clients: {path}"
            for identity_path in IDENTITY_PATHS:
                assert not any(s.startswith(identity_path) for s in strings), (path, identity_path)
    for relative in THREAD_MODULES:
        tree = ast.parse((APP_DIR / relative).read_text())
        assert not any("ai_matching" in m for m in _imports(tree)), relative


class RecordingSender:
    name = "recording"

    def __init__(self) -> None:
        self.sent: list[RenderedMessage] = []

    async def send(self, message: RenderedMessage) -> SendOutcome:
        self.sent.append(message)
        return SendOutcome(OutcomeKind.SENT, None)


CANDIDATE_ACCOUNT = str(uuid.uuid4())
ADMIN_ACCOUNT = str(uuid.uuid4())
TOKENS = {
    "admin": (ADMIN_ACCOUNT, "HL_Admin"),
    "cand": (CANDIDATE_ACCOUNT, "Candidate"),
    "ref": (str(uuid.uuid4()), "Referrer"),
}


class Peers:
    def __init__(self) -> None:
        self.identity: list[httpx.Request] = []
        self.ai: list[httpx.Request] = []

    def identity_handler(self, request: httpx.Request) -> httpx.Response:
        self.identity.append(request)
        path = request.url.path
        if path == "/auth/me":
            account, role = TOKENS[request.headers["Authorization"].removeprefix("Bearer ")]
            return httpx.Response(200, json={"id": account, "role": role})
        if path == "/internal/v1/hl-recipients":
            return httpx.Response(
                200,
                json={
                    "recipients": [
                        {"account_id": ADMIN_ACCOUNT, "email": "a@example.com", "locale": "he"}
                    ]
                },
            )
        if path.endswith("/contact"):
            return httpx.Response(200, json={"email": "c@example.com", "preferred_locale": "ar"})
        return httpx.Response(404)

    def ai_handler(self, request: httpx.Request) -> httpx.Response:
        self.ai.append(request)
        return httpx.Response(503)


def _text(requests: list[httpx.Request]) -> str:
    return "\n".join(f"{r.url} {r.content.decode(errors='replace')}" for r in requests)


@pytest.fixture
async def flow() -> AsyncIterator[dict[str, Any]]:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    maker = async_sessionmaker(engine, expire_on_commit=False)
    peers = Peers()
    identity = HttpIdentityClient(
        base_url="http://identity.internal",
        timeout_seconds=5,
        internal_api_key="k",
        transport=httpx.MockTransport(peers.identity_handler),
    )
    ai = HttpAiMatchingClient(
        base_url="http://ai.internal",
        timeout_seconds=5,
        internal_key="k",
        transport=httpx.MockTransport(peers.ai_handler),
    )
    sender = RecordingSender()
    cfg = settings(internal_ai_notes_token=AI_NOTES_TOKEN, frontend_base_url="http://f.test")
    policy = ThreadNotificationPolicy(
        sessionmaker=maker,
        identity=identity,
        notifier=EmailThreadNotifier(
            engine=DeliveryEngine(
                sender=sender,
                renderer=TemplateRenderer(),
                store=SqlDeliveryStore(maker),
                max_attempts=1,
                dedup_window_seconds=600,
            ),
            identity=identity,
        ),
        window=cfg.thread_window,
        link_base_url=cfg.thread_link_base_url,
    )
    app = create_app()

    async def session_override() -> AsyncIterator[AsyncSession]:
        async with maker() as session:
            yield session

    app.dependency_overrides[get_session] = session_override
    app.dependency_overrides[get_identity_client] = lambda: identity
    app.dependency_overrides[get_ai_matching_client] = lambda: ai
    app.dependency_overrides[get_settings] = lambda: cfg
    app.dependency_overrides[get_snapshot_isolation] = lambda: "REPEATABLE READ"
    app.state.thread_after_commit = policy.on_message
    async with maker() as db:
        record_id = (await make_record(db, account=CANDIDATE_ACCOUNT)).id
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield {
            "client": client,
            "peers": peers,
            "maker": maker,
            "record_id": record_id,
            "sender": sender,
        }
    async with maker() as db:
        threads = select(CandidateThread.id).where(CandidateThread.candidate_record_id == record_id)
        await db.execute(
            delete(ThreadNotificationState).where(ThreadNotificationState.thread_id.in_(threads))
        )
        await db.execute(
            delete(CandidateThreadMessage).where(CandidateThreadMessage.thread_id.in_(threads))
        )
        await db.execute(
            delete(CandidateThread).where(CandidateThread.candidate_record_id == record_id)
        )
        await db.execute(
            delete(EmailDeliveryRecord).where(EmailDeliveryRecord.correlation_ref.like("cthread:%"))
        )
        for model in (AiUsableNote, HumanOnlyNote):
            await db.execute(delete(model).where(model.record_id == record_id))
        await db.execute(
            text("DELETE FROM file_view_audit_entry WHERE record_id = :r"), {"r": record_id}
        )
        await db.execute(
            delete(CandidateTimelineEntry).where(CandidateTimelineEntry.record_id == record_id)
        )
        await db.execute(delete(CandidateRecord).where(CandidateRecord.id == record_id))
        await db.commit()
    await identity.aclose()
    await ai.aclose()
    await engine.dispose()


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.integration
@requires_db
async def test_thread_content_never_leaves_and_notes_never_reach_the_candidate(
    flow: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    client: AsyncClient = flow["client"]
    rid = flow["record_id"]
    admin_base = f"/admin/candidates/{rid}"

    for tier in ("AI_Usable", "Human_Only"):
        note = await client.post(
            f"{admin_base}/notes",
            json={"tier": tier, "body": f"{NOTE_MARKER} {tier}"},
            headers=_bearer("admin"),
        )
        assert note.status_code == 201
    started = await client.post(
        f"{admin_base}/threads",
        json={
            "subject": f"{SUBJECT_MARKER} <b>x</b>",
            "body": f"{BODY_MARKER} مرحبا",
            "post_key": "a",
        },
        headers=_bearer("admin"),
    )
    assert started.status_code == 201
    tid = started.json()["thread"]["id"]
    reply = await client.post(
        f"/candidates/me/threads/{tid}/messages",
        json={"body": f"{BODY_MARKER} reply", "post_key": "c"},
        headers=_bearer("cand"),
    )
    assert reply.status_code == 201
    rejected = await client.post(
        f"/candidates/me/threads/{tid}/messages",
        json={"body": BODY_MARKER * 600, "post_key": "x"},
        headers=_bearer("cand"),
    )
    assert rejected.status_code == 422
    admin_read = await client.get(f"{admin_base}/threads/{tid}", headers=_bearer("admin"))
    assert admin_read.status_code == 200

    candidate_responses = [
        await client.get("/candidates/me/threads", headers=_bearer("cand")),
        await client.get(f"/candidates/me/threads/{tid}", headers=_bearer("cand")),
        await client.get("/candidates/me/file", headers=_bearer("cand")),
        reply,
        rejected,
    ]
    assert all(r.status_code in (200, 201, 422) for r in candidate_responses)
    referrer_responses = [
        await client.get("/candidates/me/threads", headers=_bearer("ref")),
        await client.get(f"/candidates/me/threads/{tid}", headers=_bearer("ref")),
        await client.get(f"{admin_base}/threads/{tid}", headers=_bearer("ref")),
    ]
    assert all(r.status_code == 403 for r in referrer_responses)

    internal_key = {"X-Internal-Key": settings().internal_service_key}
    notes_key = {"X-Internal-Credential": AI_NOTES_TOKEN}
    ai_notes = await client.get(f"/internal/candidates/{rid}/ai-notes", headers=notes_key)
    assert ai_notes.status_code == 200
    note_ids = [n["note_id"] for n in ai_notes.json()["notes"]]
    internal = [
        ai_notes,
        *[await client.get(f"/internal/ai-notes/{n}", headers=notes_key) for n in note_ids],
        await client.get("/internal/matching/profiles", headers=internal_key),
        await client.get(f"/internal/matching/profiles/{rid}", headers=internal_key),
        await client.post(
            "/internal/v1/applications/candidates/lookup",
            json={"account_identifiers": [CANDIDATE_ACCOUNT]},
            headers=internal_key,
        ),
    ]

    maker: async_sessionmaker[AsyncSession] = flow["maker"]
    async with maker() as db:
        timeline = (
            await db.execute(
                text(
                    "SELECT row_to_json(t)::text FROM candidate_timeline_entry t "
                    "WHERE record_id = :r"
                ),
                {"r": rid},
            )
        ).all()
        audit = (
            await db.scalars(select(FileViewAuditEntry).where(FileViewAuditEntry.record_id == rid))
        ).all()
        deliveries = (
            await db.execute(
                text(
                    "SELECT row_to_json(d)::text FROM email_delivery d WHERE correlation_ref = :c"
                ),
                {"c": f"cthread:{tid}"},
            )
        ).all()
    assert len(deliveries) == 2  # the candidate (HL post), then HL (candidate post)
    assert any(a.view_type.value == "threads" for a in audit)

    places = {
        "identity-service requests": _text(flow["peers"].identity),
        "ai-matching-service requests": _text(flow["peers"].ai),
        "internal responses": "\n".join(r.text for r in internal),
        "timeline": "\n".join(row[0] for row in timeline),
        "audit": "\n".join(repr((a.admin_identifier, a.record_id, a.view_type)) for a in audit),
        "delivery records": "\n".join(row[0] for row in deliveries),
        "error body": rejected.text,
        "logs": "\n".join(r.getMessage() for r in caplog.records),
        "referrer responses": "\n".join(r.text for r in referrer_responses),
    }
    for where, content in places.items():
        for marker in THREAD_MARKERS:
            assert marker not in content, f"{marker} leaked into {where}"
    assert flow["peers"].ai == []  # no thread action calls ai-matching-service (17.4)
    candidate_text = "\n".join(r.text for r in candidate_responses)
    assert NOTE_MARKER not in candidate_text  # 17.7, 17.10
    assert ADMIN_ACCOUNT not in candidate_text  # no individual HL identity (4.8)
    # The email carries the subject only, never a body (16.3).
    bodies = "\n".join(m.body for m in flow["sender"].sent)
    assert SUBJECT_MARKER in bodies and BODY_MARKER not in bodies
