"""LocalQueue: in order, one failure does not stop the consumer, clean stop (8.14)."""

import asyncio
import uuid

import pytest

from app.core.config import ApplicationServiceConfigError, Settings
from app.worker.queue import LocalQueue, WorkItem, WorkKind, build_queue

DB = "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy"


def _items(count: int) -> list[WorkItem]:
    return [WorkItem(WorkKind.NUDGE_EMAIL, uuid.uuid4(), cycle) for cycle in range(count)]


async def test_delivers_items_in_order() -> None:
    queue = LocalQueue()
    handled: list[WorkItem] = []

    async def handler(item: WorkItem) -> None:
        handled.append(item)

    items = _items(5)
    for item in items[:2]:
        await queue.enqueue(item)  # enqueued before start: still delivered
    await queue.start(handler)
    for item in items[2:]:
        await queue.enqueue(item)
    await queue.join()
    await queue.stop()
    assert handled == items


async def test_one_failing_item_does_not_stop_the_consumer() -> None:
    queue = LocalQueue()
    handled: list[int] = []

    async def handler(item: WorkItem) -> None:
        if item.cycle == 1:
            raise RuntimeError("boom")
        handled.append(item.cycle)

    await queue.start(handler)
    for item in _items(4):
        await queue.enqueue(item)
    await queue.join()
    await queue.stop()
    assert handled == [0, 2, 3]


async def test_stop_is_clean_and_repeatable() -> None:
    queue = LocalQueue()
    started = asyncio.Event()

    async def handler(_: WorkItem) -> None:
        started.set()
        await asyncio.sleep(3600)

    await queue.start(handler)
    await queue.start(handler)  # a second start does not add a second consumer
    await queue.enqueue(_items(1)[0])
    await started.wait()
    await queue.stop()
    await queue.stop()
    await queue.enqueue(_items(1)[0])  # accepted, never handled


async def test_placement_item_has_cycle_zero() -> None:
    assert WorkItem(WorkKind.PLACEMENT, uuid.uuid4()).cycle == 0


def test_build_queue() -> None:
    assert isinstance(build_queue(Settings.model_validate({"database_url": DB})), LocalQueue)
    with pytest.raises(ApplicationServiceConfigError, match="QUEUE_KIND"):
        build_queue(Settings.model_validate({"database_url": DB, "queue_kind": "sqs"}))
