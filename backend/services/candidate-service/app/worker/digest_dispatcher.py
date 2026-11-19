"""In-process Digest_Notification dispatcher (threads Requirements 15.10 to 15.12).

Runs inside the candidate-service process: it ticks once as soon as the service starts,
so windows that ended while it was down are handled within 60 seconds of
readiness (15.10), and then every ``interval_seconds`` (30 by default), so each
due digest goes out within 60 seconds of its window's end without any user
request (15.11). Each tick only calls ``dispatch_due``, whose ``SKIP LOCKED``
claim keeps a digest to one send even with several instances (15.12). No AWS,
no SQS: a cloud scheduler is infra-baseline's concern (25.1, 25.2).
"""

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable

logger = logging.getLogger(__name__)

DEFAULT_INTERVAL_SECONDS = 30.0

Tick = Callable[[], Awaitable[object]]


class DigestDispatcher:
    def __init__(self, tick: Tick, *, interval_seconds: float = DEFAULT_INTERVAL_SECONDS) -> None:
        if not 0 < interval_seconds <= 60:
            raise ValueError("the digest dispatch interval must be within 60 seconds")
        self._tick = tick
        self._interval = interval_seconds
        self._task: asyncio.Task[None] | None = None

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    async def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name="thread-digest-dispatcher")

    async def _run(self) -> None:
        while True:
            try:
                await self._tick()
            except Exception:  # dispatch_due never raises; keep ticking regardless
                logger.exception("thread digest tick failed")
            await asyncio.sleep(self._interval)

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
