"""Background_Queue_Interface: carries Parse_Jobs to this service's worker.

``JobQueue`` is the narrow interface ParseJobService and the worker depend on.
``LocalQueue`` is the development implementation: an in-process asyncio queue
consumed by a background task in the same container. The SQS implementation (plus
a separate worker task) is a future QUEUE_KIND switch owned by infra-baseline; no
parsing logic changes when it lands (cv-upload-and-parsing 5.7, 11.1).

Messages carry only the Parse_Job id; the job row holds everything else, so a
redelivered message is harmless (processing is idempotent, 5.4).
"""

import asyncio
import contextlib
import logging
import uuid
from collections.abc import Awaitable, Callable
from typing import Protocol

from app.core.config import Settings

logger = logging.getLogger(__name__)

JobHandler = Callable[[uuid.UUID], Awaitable[None]]


class JobQueue(Protocol):
    async def enqueue(self, job_id: uuid.UUID) -> None: ...

    async def start(self, handler: JobHandler) -> None:
        """Begin delivering messages to ``handler``."""
        ...

    async def stop(self) -> None: ...


class LocalQueue:
    def __init__(self) -> None:
        self._queue: asyncio.Queue[uuid.UUID] = asyncio.Queue()
        self._consumer: asyncio.Task[None] | None = None

    async def enqueue(self, job_id: uuid.UUID) -> None:
        await self._queue.put(job_id)

    async def start(self, handler: JobHandler) -> None:
        self._consumer = asyncio.create_task(self._consume(handler))

    async def _consume(self, handler: JobHandler) -> None:
        while True:
            job_id = await self._queue.get()
            try:
                await handler(job_id)
            except Exception:
                # One failing job never stops the worker.
                logger.exception("parse job %s failed in the worker", job_id)
            finally:
                self._queue.task_done()

    async def join(self) -> None:
        """Wait until every enqueued job has been handled (tests and shutdown)."""
        await self._queue.join()

    async def stop(self) -> None:
        if self._consumer is not None:
            self._consumer.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._consumer
            self._consumer = None


def build_queue(settings: Settings) -> JobQueue:
    """Select the implementation named by QUEUE_KIND; an unknown value fails startup."""
    if settings.queue_kind == "local":
        return LocalQueue()
    raise ValueError(f"Unknown QUEUE_KIND {settings.queue_kind!r}; supported: 'local'")
