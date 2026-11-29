import uuid

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.parse_job import ParseJob, ParseJobStatus
from app.services.parsing import ExtractionNotFound, ParseJobService
from tests.conftest import requires_db

pytestmark = [pytest.mark.integration, requires_db]


class RecordingQueue:
    consumes_in_process = True

    def __init__(self) -> None:
        self.enqueued: list[uuid.UUID] = []

    async def enqueue(self, job_id: uuid.UUID) -> None:
        self.enqueued.append(job_id)

    async def start(self, handler: object) -> None:  # pragma: no cover - unused
        pass

    async def stop(self) -> None:  # pragma: no cover - unused
        pass


def _request(version: str, attempt: int = 1) -> dict[str, object]:
    return {
        "cv_version_id": version,
        "attempt": attempt,
        "file_url": "/cv-files/x?expires=1&signature=s",
        "file_type": "application/pdf",
        "callback_url": f"/internal/cv-versions/{version}/parse-status?token=t",
    }


async def test_submit_is_idempotent_per_version_and_attempt(db_session: AsyncSession) -> None:
    queue = RecordingQueue()
    service = ParseJobService(db_session, queue)
    version = str(uuid.uuid4())

    first = await service.submit(**_request(version))  # type: ignore[arg-type]
    again = await service.submit(**_request(version))  # type: ignore[arg-type]
    retry = await service.submit(**_request(version, attempt=2))  # type: ignore[arg-type]

    assert first.id == again.id and first.status is ParseJobStatus.QUEUED
    assert retry.id != first.id
    assert queue.enqueued == [first.id, retry.id]
    count = await db_session.scalar(
        select(func.count()).select_from(ParseJob).where(ParseJob.cv_version_id == version)
    )
    assert count == 2


async def test_missing_extraction_raises(db_session: AsyncSession) -> None:
    with pytest.raises(ExtractionNotFound):
        await ParseJobService(db_session, RecordingQueue()).get_extraction("nope")
