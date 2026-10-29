"""End-to-end parse flow through ai-matching-service's real HTTP surface (no AWS).

Uses the config-selected local Background_Queue_Interface and Model_Client_Interface
and the real typed candidate-service client; candidate-service is faked at its
contract: it serves the Original_File behind the presigned-style URL and accepts
status callbacks idempotently.
"""

import json
import uuid
from collections.abc import AsyncIterator

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_queue
from app.clients.candidate import HttpStatusCallbackClient
from app.core.config import Settings
from app.db.session import get_session
from app.main import create_app
from app.services.model_client import build_model_client
from app.services.queue import LocalQueue, build_queue
from app.worker.parse_worker import ParseWorker
from tests.conftest import requires_db
from tests.fakes import FakeOcr, sessions_for
from tests.fixtures.documents import docx_with_paragraphs, pdf_with_text

pytestmark = [pytest.mark.integration, requires_db]

SETTINGS = Settings(database_url="postgresql+asyncpg://unused/x")


class FakeCandidateService:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.status: dict[str, str] = {}
        self.callbacks = 0

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path.startswith("/cv-files/"):
            data = self.files.get(request.url.path)
            return httpx.Response(200, content=data) if data else httpx.Response(403)
        if request.method == "POST" and request.url.path.endswith("/parse-status"):
            assert request.url.params.get("token") == "t"
            version = request.url.path.split("/")[3]
            self.callbacks += 1
            self.status[version] = json.loads(request.content)["parse_status"]
            return httpx.Response(204)
        return httpx.Response(404)


class Flow:
    def __init__(
        self,
        client: AsyncClient,
        queue: LocalQueue,
        worker: ParseWorker,
        peer: FakeCandidateService,
    ) -> None:
        self.client = client
        self.queue = queue
        self.worker = worker
        self.peer = peer

    async def request(self, version: str, data: bytes, file_type: str, attempt: int = 1) -> None:
        self.peer.files[f"/cv-files/{version}"] = data
        response = await self.client.post(
            "/parse-jobs",
            json={
                "cv_version_id": version,
                "attempt": attempt,
                "file_url": f"/cv-files/{version}?expires=1&signature=s",
                "file_type": file_type,
                "callback_url": f"/internal/cv-versions/{version}/parse-status?token=t",
            },
        )
        assert response.status_code == 202

    async def drain(self) -> None:
        await self.queue.start(self.worker.handle)
        await self.queue.join()
        await self.queue.stop()


@pytest.fixture
async def flow(db_session: AsyncSession) -> AsyncIterator[Flow]:
    peer = FakeCandidateService()
    queue = build_queue(SETTINGS)
    assert isinstance(queue, LocalQueue)
    worker = ParseWorker(
        sessions=sessions_for(db_session),
        candidate=HttpStatusCallbackClient(
            base_url="http://candidate.internal",
            timeout_seconds=5,
            backoff_seconds=0,
            transport=httpx.MockTransport(peer.handle),
        ),
        model=build_model_client(SETTINGS),
        ocr=FakeOcr(),
        ocr_threshold=SETTINGS.ocr_threshold,
    )
    app = create_app()
    app.dependency_overrides[get_session] = lambda: db_session
    app.dependency_overrides[get_queue] = lambda: queue
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield Flow(client, queue, worker, peer)


async def test_pdf_and_hebrew_docx_are_parsed_and_reported(flow: Flow) -> None:
    pdf_version, docx_version = str(uuid.uuid4()), str(uuid.uuid4())
    pdf = pdf_with_text(["Dana Levi", "dana.levi@example.com", "Skills: Python, Docker"])
    docx = docx_with_paragraphs(["דנה לוי", "dana@example.com", "ניסיון ב-Python ו-SQL"])
    await flow.request(pdf_version, pdf, "application/pdf")
    await flow.request(
        docx_version,
        docx,
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    await flow.drain()

    assert flow.peer.status == {pdf_version: "Parsed", docx_version: "Parsed"}
    he = (await flow.client.get(f"/cv-versions/{docx_version}/extraction")).json()
    names = {f["name"]: f for f in he["fields"]}
    assert names["full_name"]["value"] == names["full_name"]["provenance"]["text"] == "דנה לוי"


async def test_corrupt_file_reports_failed_and_retry_reprocesses(flow: Flow) -> None:
    version = str(uuid.uuid4())
    await flow.request(version, b"%PDF-1.7 corrupt", "application/pdf")
    await flow.drain()
    assert flow.peer.status[version] == "Failed"
    missing = await flow.client.get(f"/cv-versions/{version}/extraction")
    assert missing.status_code == 404

    await flow.request(
        version, pdf_with_text(["Dana Levi", "dana@example.com"]), "application/pdf", 2
    )
    await flow.request(version, pdf_with_text(["ignored"]), "application/pdf", 2)  # repeat
    await flow.drain()
    assert flow.peer.status[version] == "Parsed"
    assert flow.peer.callbacks == 2  # the repeated request was not processed again
