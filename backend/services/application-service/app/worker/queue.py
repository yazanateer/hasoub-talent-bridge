"""Background queue: carries work that calls another system to this service's worker.

``WorkQueue`` is the narrow interface the services and the worker depend on.
``LocalQueue`` is the development implementation: an in-process asyncio queue
consumed by a background task in the same process. An SQS implementation is a
future QUEUE_KIND value owned by infra-baseline; no business logic changes when
it lands (NFR 4.2). Nothing here contacts AWS (8.14).

A message carries only ``(kind, application_id, cycle)``. The Application row
holds the truth, so a lost, duplicated or redelivered message is harmless: the
handler re-verifies the row, and the sweep re-enqueues anything still due.
"""

import asyncio
import contextlib
import enum
import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol

from app.core.config import KNOWN_QUEUE_KINDS, ApplicationServiceConfigError, Settings

logger = logging.getLogger(__name__)


class WorkKind(enum.StrEnum):
    NUDGE_EMAIL = "nudge_email"
    PLACEMENT = "placement"


@dataclass(frozen=True)
class WorkItem:
    kind: WorkKind
    application_id: uuid.UUID
    # The Nudge_Cycle for NUDGE_EMAIL; 0 for PLACEMENT.
    cycle: int = 0


Handler = Callable[[WorkItem], Awaitable[None]]
Enqueue = Callable[[WorkItem], Awaitable[None]]


class WorkQueue(Protocol):
    async def enqueue(self, item: WorkItem) -> None: ...

    async def start(self, handler: Handler) -> None:
        """Begin delivering items to ``handler``."""
        ...

    async def stop(self) -> None: ...


class LocalQueue:
    def __init__(self) -> None:
        self._queue: asyncio.Queue[WorkItem] = asyncio.Queue()
        self._consumer: asyncio.Task[None] | None = None

    async def enqueue(self, item: WorkItem) -> None:
        await self._queue.put(item)

    async def start(self, handler: Handler) -> None:
        if self._consumer is None:
            self._consumer = asyncio.create_task(self._consume(handler), name="work-queue")

    async def _consume(self, handler: Handler) -> None:
        while True:
            item = await self._queue.get()
            try:
                await handler(item)
            except Exception:
                # One failing item never stops the worker.
                logger.exception(
                    "work item %s for application %s failed", item.kind.value, item.application_id
                )
            finally:
                self._queue.task_done()

    async def join(self) -> None:
        """Wait until every enqueued item has been handled (tests and shutdown)."""
        await self._queue.join()

    async def stop(self) -> None:
        if self._consumer is not None:
            self._consumer.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._consumer
            self._consumer = None


def build_queue(settings: Settings) -> WorkQueue:
    """Select the implementation named by QUEUE_KIND; an unknown value fails startup."""
    if settings.queue_kind.strip().lower() == "local":
        return LocalQueue()
    raise ApplicationServiceConfigError(
        f"QUEUE_KIND={settings.queue_kind!r} is not known; "
        f"expected one of: {', '.join(KNOWN_QUEUE_KINDS)}"
    )
