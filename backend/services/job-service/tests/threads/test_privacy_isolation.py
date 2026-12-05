"""Privacy, AI-path and service-boundary invariants of job-service (threads 9.7, 9.14,
13.3, 17.2 to 17.6, 17.8, 17.9, 17.11, 19.2 to 19.5, 19.7, 19.12, 19.15, 25.9).

1. An enumeration test lists every outbound client method and every internal
   endpoint, and fails when one is added without being covered here (17.9).
2. A marker test runs a full Referrer <-> HL flow through the real HTTP clients
   (over a capturing transport, so no peer runs) and asserts that a unique marker
   in a Thread_Subject and a Message body never reaches an outbound request, an
   internal-endpoint response, a log record, a Thread_Event, a Delivery_Record, a
   candidate browsing response or an error body (17.2 to 17.5, 17.8).
3. Static boundary checks: no other service's code or database, no call to
   identity-service outside ``app/clients/`` and no AI path at all (19.2 to 19.5,
   17.4, 17.11).
"""

import ast
import inspect
import json
import logging
import os
import re
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from shared.email.engine import DeliveryEngine
from shared.email.interface import OutcomeKind, SendOutcome
from shared.email.messages import RenderedMessage
from shared.email.templates import TemplateRenderer
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.deps import get_candidate_client, get_identity_client
from app.clients.candidate import HttpCandidateClient
from app.clients.identity import HttpIdentityClient
from app.clients.referral_counts import HttpReferralCountSource
from app.core.config import get_settings
from app.db.session import get_session
from app.main import create_app
from app.models.email_delivery import EmailDeliveryRecord
from app.models.job import Job
from app.models.referrer_thread import ReferrerThread, ReferrerThreadEvent, ReferrerThreadMessage
from app.models.thread_notification import ReferrerThreadNotificationState
from app.schemas import referrer_thread as thread_schemas
from app.services.email_delivery import SqlDeliveryStore
from app.services.thread_email import EmailThreadNotifier
from app.services.thread_notifications import ThreadNotificationPolicy
from tests.conftest import requires_db
from tests.factories import make_job

APP_DIR = Path(__file__).resolve().parents[2] / "app"
SUBJECT_MARKER = "SUBJ-MARKER-5e1f"
BODY_MARKER = "BODY-MARKER-9c2d"
MARKERS = (SUBJECT_MARKER, BODY_MARKER)

# Every outbound client method, with how this suite covers it. A new public
# method on an Http* client fails test_every_outbound_call_is_enumerated.
OUTBOUND = {
    "HttpIdentityClient.resolve_session": "exercised by the marker flow (bearer only)",
    "HttpIdentityClient.get_standing": "exercised by the marker flow (account id only)",
    "HttpIdentityClient.get_standings": "ids only: job listing, never called with thread data",
    "HttpIdentityClient.list_hl_recipients": "exercised by the marker flow (no body)",
    "HttpIdentityClient.get_contact": "exercised by the marker flow (account id only)",
    "HttpCandidateClient.get_own_lifecycle": "exercised by candidate browsing in the flow",
    "HttpReferralCountSource.get_counts": "job ids only; never called by thread code",
}
# Every endpoint an internal service may call (17.3).
INTERNAL_ROUTES = {
    ("GET", "/internal/v1/jobs/{job_id}"),
    ("POST", "/internal/v1/jobs/batch"),
    ("GET", "/internal/v1/jobs"),
}


def _public_async_methods(cls: type) -> set[str]:
    return {
        f"{cls.__name__}.{name}"
        for name, member in inspect.getmembers(cls, inspect.iscoroutinefunction)
        if not name.startswith("_") and name != "aclose"
    }


def test_every_outbound_call_is_enumerated() -> None:
    found = set()
    for cls in (HttpIdentityClient, HttpCandidateClient, HttpReferralCountSource):
        found |= _public_async_methods(cls)
    assert found == set(OUTBOUND), "cover the new outbound call in this privacy suite"
    clients = {p.name for p in (APP_DIR / "clients").glob("*.py")} - {"__init__.py"}
    # job_application_counts.py (admin-dashboard-and-analytics) sends job ids only,
    # never thread content: see tests/clients/test_job_application_counts_client.py.
    # safe_fetch.py (external-job-feed) sends GET requests to Provider job boards with a
    # board name or page URL only; ai_matching.py (external-job-feed) sends one
    # External_Job_Version's Provider text for Normalization. No thread module imports
    # either (checked below and in test_no_other_service_code_or_database_is_referenced).
    assert clients == {
        "identity.py",
        "candidate.py",
        "referral_counts.py",
        "job_application_counts.py",
        "safe_fetch.py",
        "ai_matching.py",
    }
    for path in _python_files():
        if _is_thread_module(path):
            assert "app.clients.safe_fetch" not in path.read_text(), path


def test_every_internal_endpoint_is_enumerated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy")
    get_settings.cache_clear()
    app = create_app()
    get_settings.cache_clear()
    routes = {
        (method.upper(), path)
        for path, operations in app.openapi()["paths"].items()
        if path.startswith("/internal")
        for method in operations
    }
    assert routes == INTERNAL_ROUTES, "cover the new internal endpoint in this privacy suite"


def test_no_role_view_carries_candidate_data_or_content_in_events() -> None:
    for name in ("ThreadSummaryReferrer", "MessageReferrer", "ThreadReferrerView"):
        schema = json.dumps(getattr(thread_schemas, name).model_json_schema())
        assert "candidate" not in schema.lower()
    event_fields = set(thread_schemas.ThreadEventOut.model_fields)
    assert not {"body", "subject"} & event_fields
    assert not {"body", "subject"} & {c.name for c in ReferrerThreadEvent.__table__.columns}


# identity-service contract paths; only app/clients/identity.py may name them (19.5).
IDENTITY_PATHS = (
    "/auth/me",
    "/internal/v1/referrers",
    "/internal/v1/hl-recipients",
    "/internal/accounts",
)


# external-job-feed: the modules that may name ai-matching-service. Each belongs to the
# feed, which sends Provider job text (never thread content) for Normalization.
FEED_AI_MODULES = frozenset({"core/external_job_settings.py", "clients/ai_matching.py"})


def _is_thread_module(path: Path) -> bool:
    return "thread" in path.name


def _python_files() -> list[Path]:
    return sorted(APP_DIR.rglob("*.py"))


def _code_strings(tree: ast.AST) -> list[str]:
    """String constants used as code, i.e. not module, class or function docstrings."""
    docstrings: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                docstrings.add(id(body[0].value))
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in docstrings
    ]


def test_no_other_service_code_or_database_is_referenced() -> None:
    for path in _python_files():
        tree = ast.parse(path.read_text())
        imports: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                imports.append(node.module)
            elif isinstance(node, ast.Import):
                imports.extend(alias.name for alias in node.names)
        # Only this service's ``app``, the shared technical package and libraries (19.3).
        for module in imports:
            assert not module.startswith(("services", "backend")), (path, module)
        code = "\n".join(_code_strings(tree))
        # No AI path (17.2, 17.4, 17.11) and no other service's database (19.2). Only the
        # External_Job_Feed's own modules may name ai-matching-service (its
        # Normalization contract), and no thread module imports one of them (below).
        if path.relative_to(APP_DIR).as_posix() not in FEED_AI_MODULES:
            assert not re.search(r"ai[-_]matching|embedding|vector", code, re.IGNORECASE), path
        if _is_thread_module(path):
            feed_imports = {
                f"app.{m.removesuffix('.py').replace('/', '.')}" for m in FEED_AI_MODULES
            }
            assert not feed_imports & set(imports), path
        assert not re.search(r"5432/(candidate|identity|application|ai_matching)", code), path
        is_client = path.parent.name == "clients"
        if not is_client:
            assert "httpx" not in imports, f"outbound HTTP outside app/clients: {path}"
            for identity_path in (
                "/auth/me",
                "/internal/v1/referrers",
                "/internal/v1/hl-recipients",
                "/internal/accounts",
            ):
                assert not any(identity_path in c for c in _code_strings(tree)), path


class RecordingSender:
    name = "recording"

    def __init__(self) -> None:
        self.sent: list[RenderedMessage] = []

    async def send(self, message: RenderedMessage) -> SendOutcome:
        self.sent.append(message)
        return SendOutcome(OutcomeKind.SENT, None)


REF = uuid.uuid4()
ADMIN = uuid.uuid4()
TOKENS = {
    "ref": (REF, "Referrer"),
    "admin": (ADMIN, "HL_Admin"),
    "cand": (uuid.uuid4(), "Candidate"),
}


class Peers:
    """identity-service and candidate-service, answered from a capturing transport."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if path == "/auth/me":
            token = request.headers["Authorization"].removeprefix("Bearer ")
            account, role = TOKENS[token]
            return httpx.Response(200, json={"id": str(account), "role": role})
        if path.endswith("/standing"):
            return httpx.Response(
                200,
                json={
                    "account_id": path.split("/")[-2],
                    "role": "Referrer",
                    "approval_state": "Approved",
                    "full_name": None,
                    "company_name": None,
                },
            )
        if path == "/internal/v1/hl-recipients":
            return httpx.Response(
                200,
                json={
                    "recipients": [
                        {"account_id": str(ADMIN), "email": "a@example.com", "locale": "ar"}
                    ]
                },
            )
        if path.endswith("/contact"):
            return httpx.Response(200, json={"email": "x@example.com", "preferred_locale": "he"})
        if path == "/candidates/me":
            return httpx.Response(200, json={"lifecycle_state": "Approved_Active"})
        return httpx.Response(404)

    def payloads(self) -> list[str]:
        return [f"{r.url} {r.headers} {r.content.decode(errors='replace')}" for r in self.requests]


@pytest.fixture
async def flow() -> AsyncIterator[
    tuple[
        FastAPI,
        AsyncClient,
        Peers,
        async_sessionmaker[AsyncSession],
        list[uuid.UUID],
        RecordingSender,
    ]
]:  # noqa: E501
    engine = create_async_engine(os.environ["DATABASE_URL"])
    maker = async_sessionmaker(engine, expire_on_commit=False)
    peers = Peers()
    transport = httpx.MockTransport(peers.handler)
    identity = HttpIdentityClient(
        base_url="http://identity.internal",
        timeout_seconds=5,
        internal_api_key="k",
        transport=transport,
    )
    candidates = HttpCandidateClient(
        base_url="http://candidate.internal", timeout_seconds=5, transport=transport
    )
    sender = RecordingSender()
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
        window=get_settings().thread_window,
        link_base_url="http://frontend.test",
    )
    app = create_app()

    async def session_override() -> AsyncIterator[AsyncSession]:
        async with maker() as session:
            yield session

    app.dependency_overrides[get_session] = session_override
    app.dependency_overrides[get_identity_client] = lambda: identity
    app.dependency_overrides[get_candidate_client] = lambda: candidates
    app.state.thread_after_commit = policy.on_message
    threads: list[uuid.UUID] = []
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield app, client, peers, maker, threads, sender
    async with maker() as db:
        for model in (ReferrerThreadEvent, ReferrerThreadMessage):
            await db.execute(delete(model).where(model.thread_id.in_(threads)))
        await db.execute(
            delete(ReferrerThreadNotificationState).where(
                ReferrerThreadNotificationState.thread_id.in_(threads)
            )
        )
        await db.execute(delete(ReferrerThread).where(ReferrerThread.id.in_(threads)))
        await db.execute(
            delete(EmailDeliveryRecord).where(
                EmailDeliveryRecord.correlation_ref.in_([f"rthread:{t}" for t in threads])
            )
        )
        await db.execute(delete(Job).where(Job.posted_by == REF))
        await db.commit()
    await identity.aclose()
    await candidates.aclose()
    await engine.dispose()


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.integration
@requires_db
async def test_thread_content_never_leaves_through_any_other_path(
    flow: Any, caplog: pytest.LogCaptureFixture
) -> None:
    app, client, peers, maker, threads, sender = flow
    caplog.set_level(logging.DEBUG)
    async with maker() as db:
        job_id = (await make_job(db, posted_by=REF)).id

    started = await client.post(
        f"/referrer/jobs/{job_id}/threads",
        json={
            "subject": f"<b>{SUBJECT_MARKER}</b> مرحبا",
            "body": f"{BODY_MARKER} שלום",
            "post_key": "k1",
        },
        headers=_bearer("ref"),
    )
    assert started.status_code == 201
    thread_id = started.json()["thread"]["id"]
    threads.append(uuid.UUID(thread_id))
    reply = await client.post(
        f"/admin/referrer-threads/{thread_id}/messages",
        json={"body": f"reply {BODY_MARKER}", "post_key": "h1"},
        headers=_bearer("admin"),
    )
    assert reply.status_code == 201
    rejected = await client.post(
        f"/referrer/threads/{thread_id}/messages",
        json={"body": BODY_MARKER * 1000, "post_key": "x"},
        headers=_bearer("ref"),
    )
    assert rejected.status_code == 422

    internal_key = {"X-Internal-Api-Key": get_settings().job_internal_api_key}
    internal = [
        await client.get(f"/internal/v1/jobs/{job_id}", headers=internal_key),
        await client.post(
            "/internal/v1/jobs/batch", json={"ids": [str(job_id)]}, headers=internal_key
        ),
        await client.get("/internal/v1/jobs", headers=internal_key),
    ]
    assert all(r.status_code == 200 for r in internal)
    browsing = [
        await client.get("/candidate/jobs", headers=_bearer("cand")),
        await client.get(f"/candidate/jobs/{job_id}", headers=_bearer("cand")),
    ]
    assert all(r.status_code == 200 for r in browsing)
    events = await client.get(
        f"/admin/referrer-threads/{thread_id}/events", headers=_bearer("admin")
    )

    async with maker() as db:
        stored_events = (
            await db.scalars(
                select(ReferrerThreadEvent).where(ReferrerThreadEvent.thread_id == thread_id)
            )
        ).all()
        deliveries = (
            await db.scalars(
                select(EmailDeliveryRecord).where(
                    EmailDeliveryRecord.correlation_ref == f"rthread:{thread_id}"
                )
            )
        ).all()
    assert len(stored_events) == 2 and len(deliveries) == 2

    places = {
        "outbound request": "\n".join(peers.payloads()),
        "internal response": "\n".join(r.text for r in internal),
        "candidate browsing": "\n".join(r.text for r in browsing),
        "thread events": events.text
        + "\n".join(
            repr({c: getattr(e, c) for c in ("event_type", "author_label")}) for e in stored_events
        ),
        "delivery records": "\n".join(
            repr({c.name: getattr(d, c.name) for c in EmailDeliveryRecord.__table__.columns})
            for d in deliveries
        ),
        "error body": rejected.text,
        "logs": "\n".join(r.getMessage() for r in caplog.records),
    }
    for where, text in places.items():
        for marker in MARKERS:
            assert marker not in text, f"{marker} leaked into {where}"
    # Browsing carries no thread data at all (9.14).
    assert "thread" not in "\n".join(r.text for r in browsing).lower()
    # The email itself carries the subject but never a body (16.3, 16.4).
    bodies = "\n".join(m.body for m in sender.sent)
    assert SUBJECT_MARKER in bodies and BODY_MARKER not in bodies
    assert all(SUBJECT_MARKER not in m.subject for m in sender.sent)
