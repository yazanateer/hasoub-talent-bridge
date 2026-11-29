"""Background_Queue_Interface: carries Parse_Jobs to this service's worker.

``JobQueue`` is the narrow interface ParseJobService and the worker depend on.
``LocalQueue`` is the development implementation: an in-process asyncio queue
consumed by a background task in the same container. ``SqsQueue``
(app/services/queue_sqs.py, infra-baseline 2.4) is the cloud one, QUEUE_KIND=sqs,
consumed by the separate Worker (``python -m app.worker``); no parsing logic
differs (cv-upload-and-parsing 5.7, 11.1).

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
    # True: the service process consumes (local). False: the Worker does (sqs).
    consumes_in_process: bool

    async def enqueue(self, job_id: uuid.UUID) -> None: ...

    async def start(self, handler: JobHandler) -> None:
        """Begin delivering messages to ``handler``."""
        ...

    async def stop(self) -> None: ...


class LocalQueue:
    consumes_in_process = True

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


def build_queue(settings: Settings, *, match: bool = False) -> JobQueue:
    """Select the implementation named by QUEUE_KIND; an unknown value fails startup.

    ``match`` selects the match-task queue (MATCH_QUEUE_URL) instead of the
    Parse_Job queue (QUEUE_URL); with the local kind both are in-process queues.
    """
    if settings.queue_kind == "local":
        return LocalQueue()
    if settings.queue_kind == "sqs":
        # Imported only when selected, so the local setup never loads boto3 (4.10).
        from app.services.queue_sqs import SqsQueue

        return SqsQueue(
            name="match" if match else "parse",
            queue_url=settings.match_queue_url if match else settings.queue_url,
            url_setting="MATCH_QUEUE_URL" if match else "QUEUE_URL",
            region=settings.cloud_region,
            max_attempts=settings.queue_max_attempts,
        )
    raise ValueError(f"Unknown QUEUE_KIND {settings.queue_kind!r}; supported: 'local', 'sqs'")
