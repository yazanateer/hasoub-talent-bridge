"""Candidate CV endpoints against the ASGI app, a rolled-back database and faked peers."""

import uuid
from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_session, get_cv_service
from app.main import create_app
from app.models.candidate_record import CandidateRecord
from app.models.enums import LifecycleState, ParseStatus
from app.services.cv import CvService
from app.services.session import Role, Session
from tests.conftest import requires_db
from tests.fakes.cv import PDF_BYTES, FakeAiMatching, FakeObjectStore
from tests.services.test_cv_service import _settings

pytestmark = [pytest.mark.integration, requires_db]


class Harness:
    def __init__(self, app: FastAPI, client: AsyncClient, db: AsyncSession) -> None:
        self.app = app
        self.client = client
        self.db = db
        self.ai = FakeAiMatching()
        self.service = CvService(
            db, _settings(max_cv_file_size_bytes="1000"), FakeObjectStore(), self.ai
        )
        app.dependency_overrides[get_cv_service] = lambda: self.service

    def act_as(self, session: Session | None) -> None:
        if session is None:
            self.app.dependency_overrides.pop(get_current_session, None)
        else:
            self.app.dependency_overrides[get_current_session] = lambda: session

    async def register(self, account: str) -> CandidateRecord:
        record = CandidateRecord(
            id=uuid.uuid4(),
            account_identifier=account,
            is_current=True,
            full_name="Dana",
            contact_email="dana@example.com",
            phone_number="+972500000000",
            location="Haifa",
            years_experience=3,
            lifecycle_state=LifecycleState.REGISTERED,
        )
        self.db.add(record)
        await self.db.commit()
        return record


@pytest.fixture
async def harness(db_session: AsyncSession) -> AsyncIterator[Harness]:
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield Harness(app, client, db_session)


def _pdf(data: bytes = PDF_BYTES) -> dict[str, tuple[str, bytes, str]]:
    return {"file": ("cv.pdf", data, "application/pdf")}


async def test_unauthenticated_is_401_before_any_role_check(harness: Harness) -> None:
    harness.act_as(None)
    response = await harness.client.post("/candidates/me/cv", files=_pdf())
    assert response.status_code == 401
    assert (await harness.client.get("/candidates/me/cv")).status_code == 401


async def test_non_candidate_roles_are_403(harness: Harness) -> None:
    for role in (Role.REFERRER, Role.HL_ADMIN):
        harness.act_as(Session("x", role))
        assert (await harness.client.post("/candidates/me/cv", files=_pdf())).status_code == 403
        assert (await harness.client.get("/candidates/me/cv")).status_code == 403


async def test_upload_review_confirm_flow(harness: Harness) -> None:
    account = f"acct-{uuid.uuid4()}"
    await harness.register(account)
    harness.act_as(Session(account, Role.CANDIDATE))

    response = await harness.client.post("/candidates/me/cv", files=_pdf())
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["parse_status"] == "Parsing" and body["is_current"] is True
    assert "storage_ref" not in body
    version_id = body["id"]

    # Not Parsed yet: review and confirm are conflicts naming the status.
    conflict = await harness.client.post(f"/candidates/me/cv/versions/{version_id}/confirm")
    assert conflict.status_code == 409
    assert conflict.json()["error"]["parse_status"] == "Parsing"

    await harness.service.apply_reported_status(
        version_id=uuid.UUID(version_id),
        attempt=1,
        status=ParseStatus.PARSED,
        token=harness.service.callback_token(uuid.UUID(version_id), 1),
    )
    extraction = await harness.client.get(f"/candidates/me/cv/versions/{version_id}/extraction")
    assert extraction.status_code == 200
    first = extraction.json()["fields"][0]
    assert set(first) == {"name", "value", "confidence", "provenance", "corrected_value"}

    corrected = await harness.client.put(
        f"/candidates/me/cv/versions/{version_id}/corrections",
        json={"corrections": {"skills": "Python, SQL"}},
    )
    assert corrected.status_code == 200
    assert corrected.json()["corrections"] == {"skills": "Python, SQL"}

    confirmed = await harness.client.post(
        f"/candidates/me/cv/versions/{version_id}/confirm", json={"corrections": {}}
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["parse_status"] == "Confirmed"
    assert confirmed.json()["confirmed_facts"]["skills"] == "Python, SQL"

    document = (await harness.client.get("/candidates/me/cv")).json()
    assert document["current_facts"]["email"] == "dana@example.com"

    access = await harness.client.get(f"/candidates/me/cv/versions/{version_id}/file")
    assert access.status_code == 200 and access.json()["url"].startswith("/cv-files/")


async def test_validation_errors_name_the_rule(harness: Harness) -> None:
    account = f"acct-{uuid.uuid4()}"
    await harness.register(account)
    harness.act_as(Session(account, Role.CANDIDATE))

    too_big = await harness.client.post("/candidates/me/cv", files=_pdf(PDF_BYTES * 50))
    assert too_big.status_code == 422
    assert too_big.json()["error"] == {
        "code": "cv_file_too_large",
        "message": "The CV must be at most 1000 bytes.",
        "field": "file",
        "max_file_size_bytes": 1000,
    }
    wrong = await harness.client.post(
        "/candidates/me/cv", files={"file": ("cv.txt", b"plain text", "text/plain")}
    )
    assert wrong.status_code == 422
    assert wrong.json()["error"]["code"] == "cv_file_type_not_accepted"
    empty = await harness.client.post("/candidates/me/cv", files=_pdf(b""))
    assert empty.json()["error"]["code"] == "cv_file_empty"
    missing = await harness.client.post("/candidates/me/cv")
    assert missing.status_code == 422


async def test_other_candidates_cv_is_403(harness: Harness) -> None:
    owner, other = f"acct-{uuid.uuid4()}", f"acct-{uuid.uuid4()}"
    await harness.register(owner)
    await harness.register(other)
    harness.act_as(Session(owner, Role.CANDIDATE))
    version_id = (await harness.client.post("/candidates/me/cv", files=_pdf())).json()["id"]

    harness.act_as(Session(other, Role.CANDIDATE))
    for method, path in (
        ("GET", f"/candidates/me/cv/versions/{version_id}/file"),
        ("GET", f"/candidates/me/cv/versions/{version_id}/extraction"),
        ("POST", f"/candidates/me/cv/versions/{version_id}/confirm"),
        ("POST", f"/candidates/me/cv/versions/{version_id}/retry"),
    ):
        assert (await harness.client.request(method, path)).status_code == 403, path


async def test_admin_reads_any_cv_with_admin_shapes(harness: Harness) -> None:
    account = f"acct-{uuid.uuid4()}"
    record = await harness.register(account)
    harness.act_as(Session(account, Role.CANDIDATE))
    version_id = (await harness.client.post("/candidates/me/cv", files=_pdf())).json()["id"]
    self_keys = set((await harness.client.get("/candidates/me/cv")).json()["versions"][0])

    harness.act_as(Session("admin", Role.HL_ADMIN))
    document = await harness.client.get(f"/admin/candidates/{record.id}/cv")
    assert document.status_code == 200
    admin_version = document.json()["versions"][0]
    assert set(admin_version) - self_keys == {"document_id", "attempt", "created_at"}
    assert "storage_ref" not in admin_version
    access = await harness.client.get(
        f"/admin/candidates/{record.id}/cv/versions/{version_id}/file"
    )
    assert access.status_code == 200 and access.json()["original_file_name"] == "cv.pdf"
    missing = await harness.client.get(f"/admin/candidates/{uuid.uuid4()}/cv")
    assert missing.status_code == 404

    harness.act_as(Session(account, Role.CANDIDATE))
    assert (await harness.client.get(f"/admin/candidates/{record.id}/cv")).status_code == 403


async def test_internal_callback_is_token_gated_and_idempotent(harness: Harness) -> None:
    account = f"acct-{uuid.uuid4()}"
    await harness.register(account)
    harness.act_as(Session(account, Role.CANDIDATE))
    version_id = (await harness.client.post("/candidates/me/cv", files=_pdf())).json()["id"]
    [request] = harness.ai.requests
    callback = request.callback_url

    forged = await harness.client.post(
        f"/internal/cv-versions/{version_id}/parse-status?token=forged",
        json={"attempt": 1, "parse_status": "Parsed"},
    )
    assert forged.status_code == 403
    for _ in range(2):  # repeated callback is a no-op success
        response = await harness.client.post(
            callback, json={"attempt": 1, "parse_status": "Parsed"}
        )
        assert response.status_code == 204
    status_now = (await harness.client.get("/candidates/me/cv")).json()["versions"][0]
    assert status_now["parse_status"] == "Parsed"
    bad = await harness.client.post(callback, json={"attempt": 1, "parse_status": "Confirmed"})
    assert bad.status_code == 422  # only terminal parse outcomes may be reported
