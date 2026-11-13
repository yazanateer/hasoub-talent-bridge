"""End-to-end CV flow through candidate-service's real HTTP surface (no AWS).

Uses the config-selected local Object_Storage_Interface and the real typed
ai-matching client; ai-matching-service is faked at its published HTTP contract.
The fake peer reads the Original_File through the presigned-style URL and reports
outcomes through the internal status-callback URL, exactly as the worker does.
"""

import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_session
from app.clients.ai_matching import HttpAiMatchingClient
from app.db.session import get_session
from app.main import create_app
from app.models.candidate_record import CandidateRecord
from app.models.enums import LifecycleState
from app.services.object_storage import LocalObjectStore, build_object_store
from app.services.session import Role, Session
from tests.conftest import requires_db
from tests.fakes.cv import PDF_BYTES, docx_bytes
from tests.services.test_cv_service import _settings

pytestmark = [pytest.mark.integration, requires_db]

ME = "/candidates/me/cv"


class FakeAiMatchingPeer:
    """ai-matching-service's parse contract, served in memory."""

    def __init__(self) -> None:
        self.available = True
        self.jobs: list[dict[str, object]] = []
        # C3 profile-confirmed events, as received (matching-and-scoring).
        self.profile_events: list[dict[str, object]] = []
        # False fails only the C3 route while parsing and extraction stay up.
        self.accepts_profile_events = True

    def handle(self, request: httpx.Request) -> httpx.Response:
        if not self.available:
            raise httpx.ConnectError("refused", request=request)
        if request.method == "POST" and request.url.path == "/internal/profile-events":
            if not self.accepts_profile_events:
                raise httpx.ConnectError("refused", request=request)
            if request.headers.get("X-Internal-Key") != "dev-internal-key":
                return httpx.Response(401)
            self.profile_events.append(httpx.Response(200, content=request.content).json())
            return httpx.Response(202, json={"accepted": True})
        if request.method == "POST" and request.url.path == "/parse-jobs":
            job = httpx.Response(200, content=request.content).json()
            self.jobs.append(job)
            return httpx.Response(
                202, json={"cv_version_id": job["cv_version_id"], "parse_status": "Parsing"}
            )
        if request.method == "GET" and request.url.path.endswith("/extraction"):
            version = request.url.path.split("/")[2]
            return httpx.Response(
                200,
                json={
                    "cv_version_id": version,
                    "fields": [
                        {
                            "name": "email",
                            "value": f"dana+{version[:4]}@example.com",
                            "confidence": 0.95,
                            "provenance": {"start": 0, "end": 21, "text": "dana@example.com"},
                        },
                        {
                            "name": "skill_1",
                            "value": "Python",
                            "confidence": 0.7,
                            "provenance": {"start": 30, "end": 36, "text": "Python"},
                        },
                    ],
                },
            )
        return httpx.Response(404)

    async def process(self, candidate: AsyncClient, expected: bytes, outcome: str) -> None:
        """What the worker does for the latest job: fetch the file, then call back."""
        job = self.jobs[-1]
        file = await candidate.get(str(job["file_url"]))
        assert file.status_code == 200 and file.content == expected
        callback = await candidate.post(
            str(job["callback_url"]), json={"attempt": job["attempt"], "parse_status": outcome}
        )
        assert callback.status_code == 204


@pytest.fixture
async def flow(
    db_session: AsyncSession, tmp_path: Path
) -> AsyncIterator[tuple[AsyncClient, FakeAiMatchingPeer]]:
    account = f"acct-{uuid.uuid4()}"
    db_session.add(
        CandidateRecord(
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
    )
    await db_session.commit()

    peer = FakeAiMatchingPeer()
    app = create_app()
    store = build_object_store(_settings(object_store_location=str(tmp_path)))
    assert isinstance(store, LocalObjectStore)
    app.state.object_store = store
    app.state.ai_matching_client = HttpAiMatchingClient(
        base_url="http://ai-matching.internal",
        timeout_seconds=5,
        internal_key="dev-internal-key",
        transport=httpx.MockTransport(peer.handle),
    )
    app.dependency_overrides[get_session] = lambda: db_session
    app.dependency_overrides[get_current_session] = lambda: Session(account, Role.CANDIDATE)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client, peer


async def _current(client: AsyncClient) -> dict[str, object]:
    document = (await client.get(ME)).json()
    return next(v for v in document["versions"] if v["is_current"])


async def test_upload_parse_review_confirm(flow: tuple[AsyncClient, FakeAiMatchingPeer]) -> None:
    client, peer = flow
    uploaded = await client.post(ME, files={"file": ("cv.pdf", PDF_BYTES, "application/pdf")})
    assert uploaded.status_code == 201 and uploaded.json()["parse_status"] == "Parsing"
    version_id = uploaded.json()["id"]
    assert peer.jobs[-1]["cv_version_id"] == version_id
    assert "ai-matching.internal" not in uploaded.text

    await peer.process(client, PDF_BYTES, "Parsed")
    assert (await _current(client))["parse_status"] == "Parsed"
    extraction = await client.get(f"{ME}/versions/{version_id}/extraction")
    assert extraction.status_code == 200 and extraction.json()["fields"][0]["confidence"] == 0.95

    confirmed = await client.post(f"{ME}/versions/{version_id}/confirm", json={"corrections": {}})
    assert confirmed.status_code == 200 and confirmed.json()["parse_status"] == "Confirmed"
    assert (await client.get(ME)).json()["current_facts"] is not None


async def test_unavailable_then_retry(flow: tuple[AsyncClient, FakeAiMatchingPeer]) -> None:
    client, peer = flow
    peer.available = False
    uploaded = await client.post(ME, files={"file": ("cv.pdf", PDF_BYTES, "application/pdf")})
    assert uploaded.status_code == 201 and uploaded.json()["parse_status"] == "Failed"
    version_id = uploaded.json()["id"]
    assert uploaded.json()["file_size_bytes"] == len(PDF_BYTES)
    file_url = (await client.get(f"{ME}/versions/{version_id}/file")).json()["url"]
    assert (await client.get(file_url)).content == PDF_BYTES  # original preserved

    peer.available = True
    retried = await client.post(f"{ME}/versions/{version_id}/retry")
    assert retried.status_code == 200 and retried.json()["parse_status"] == "Parsing"
    assert peer.jobs[-1]["attempt"] == 2
    await peer.process(client, PDF_BYTES, "Parsed")
    assert (await _current(client))["parse_status"] == "Parsed"


async def test_reupload_keeps_prior_facts_current_until_confirmed(
    flow: tuple[AsyncClient, FakeAiMatchingPeer],
) -> None:
    client, peer = flow
    first = (await client.post(ME, files={"file": ("a.pdf", PDF_BYTES, "application/pdf")})).json()
    await peer.process(client, PDF_BYTES, "Parsed")
    await client.post(f"{ME}/versions/{first['id']}/confirm", json={"corrections": {}})
    first_facts = (await client.get(ME)).json()["current_facts"]

    docx = docx_bytes()
    second = (await client.post(ME, files={"file": ("b.docx", docx, "application/msword")})).json()
    assert second["is_current"] and second["detected_file_type"].endswith("document")
    document = (await client.get(ME)).json()
    assert document["current_facts"] == first_facts  # newer version not yet confirmed

    await peer.process(client, docx, "Parsed")
    await client.post(f"{ME}/versions/{second['id']}/confirm", json={"corrections": {}})
    document = (await client.get(ME)).json()
    assert document["current_facts"] != first_facts
    prior = next(v for v in document["versions"] if v["id"] == first["id"])
    assert prior["parse_status"] == "Confirmed" and prior["confirmed_facts"] == first_facts
