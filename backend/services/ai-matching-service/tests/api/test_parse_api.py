import uuid
from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_queue
from app.db.session import get_session
from app.main import create_app
from app.services.model_client import StubModelClient
from app.services.queue import LocalQueue
from app.worker.parse_worker import ParseWorker
from tests.conftest import requires_db
from tests.fakes import FakeCandidateService, FakeOcr, sessions_for
from tests.fixtures.documents import pdf_with_text

pytestmark = [pytest.mark.integration, requires_db]

PDF = pdf_with_text(["Dana Levi", "dana.levi@example.com", "Skills: Python, SQL"])


class Harness:
    def __init__(
        self,
        client: AsyncClient,
        queue: LocalQueue,
        candidate: FakeCandidateService,
        worker: ParseWorker,
    ) -> None:
        self.client = client
        self.queue = queue
        self.candidate = candidate
        self.worker = worker

    async def drain(self) -> None:
        """Run the worker over everything enqueued (the test session is not shareable)."""
        await self.queue.start(self.worker.handle)
        await self.queue.join()


@pytest.fixture
async def harness(db_session: AsyncSession) -> AsyncIterator[Harness]:
    app = create_app()
    queue = LocalQueue()
    candidate = FakeCandidateService({"/cv-files/a?expires=1&signature=s": PDF})
    worker = ParseWorker(
        sessions=sessions_for(db_session),
        candidate=candidate,
        model=StubModelClient(),
        ocr=FakeOcr(),
        ocr_threshold=20,
    )
    app.dependency_overrides[get_session] = lambda: db_session
    app.dependency_overrides[get_queue] = lambda: queue
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield Harness(client, queue, candidate, worker)
    await queue.stop()


def _body(version: str, attempt: int = 1) -> dict[str, object]:
    return {
        "cv_version_id": version,
        "attempt": attempt,
        "file_url": "/cv-files/a?expires=1&signature=s",
        "file_type": "application/pdf",
        "callback_url": f"/internal/cv-versions/{version}/parse-status?token=t",
    }


async def test_parse_request_is_accepted_enqueued_processed_and_reported(
    harness: Harness,
) -> None:
    version = str(uuid.uuid4())
    response = await harness.client.post("/parse-jobs", json=_body(version))
    assert response.status_code == 202
    assert response.json() == {"cv_version_id": version, "parse_status": "Parsing"}
    repeat = await harness.client.post("/parse-jobs", json=_body(version))
    assert repeat.status_code == 202
    await harness.drain()

    assert harness.candidate.reports == [(version, 1, "Parsed")]  # enqueued once
    extraction = await harness.client.get(f"/cv-versions/{version}/extraction")
    assert extraction.status_code == 200
    fields = {f["name"]: f for f in extraction.json()["fields"]}
    email = fields["email"]
    assert email["value"] == email["provenance"]["text"] == "dana.levi@example.com"
    assert 0 <= email["confidence"] <= 1


async def test_contract_validation_and_missing_extraction(harness: Harness) -> None:
    bad = await harness.client.post("/parse-jobs", json={**_body("v"), "file_type": "text/plain"})
    assert bad.status_code == 422
    missing = await harness.client.get(f"/cv-versions/{uuid.uuid4()}/extraction")
    assert missing.status_code == 404
