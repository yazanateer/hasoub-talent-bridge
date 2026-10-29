import uuid

import pytest

from app.core.config import Settings
from app.services.queue import LocalQueue, build_queue


async def test_local_queue_delivers_in_order_and_survives_handler_errors() -> None:
    queue = LocalQueue()
    seen: list[uuid.UUID] = []
    ids = [uuid.uuid4() for _ in range(3)]

    async def handler(job_id: uuid.UUID) -> None:
        seen.append(job_id)
        if job_id == ids[0]:
            raise RuntimeError("boom")

    await queue.start(handler)
    for job_id in ids:
        await queue.enqueue(job_id)
    await queue.join()
    await queue.stop()
    assert seen == ids


def test_build_queue_selects_by_config() -> None:
    settings = Settings(database_url="postgresql+asyncpg://x/y")
    assert isinstance(build_queue(settings), LocalQueue)
    with pytest.raises(ValueError):
        build_queue(Settings(database_url="postgresql+asyncpg://x/y", queue_kind="sqs"))
