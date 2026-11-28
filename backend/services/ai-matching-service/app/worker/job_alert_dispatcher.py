"""Ticks the daily Alert_Run (job-alerts design "Run, step by step", step 1).

Runs inside the ai-matching-service process, like candidate-service's
DigestDispatcher: it ticks once as soon as the service starts, so a run missed
while the service was down happens at once (2.6), and then every
``interval_seconds`` (60). Each tick only calls ``JobAlertRunService.tick``,
whose advisory lock lets one instance run the day and whose due check decides
whether there is anything to do (2.4, 5.3).

While ``JOB_ALERTS_ENABLED`` is false the dispatcher never starts: no tick, no
query, no email.
"""

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable

logger = logging.getLogger(__name__)

DEFAULT_INTERVAL_SECONDS = 60.0
Tick = Callable[[], Awaitable[object]]


class JobAlertDispatcher:
    def __init__(
        self, tick: Tick, *, enabled: bool, interval_seconds: float = DEFAULT_INTERVAL_SECONDS
    ) -> None:
        if not 0 < interval_seconds <= 3600:
            raise ValueError("the job alert tick interval must be within an hour")
        self._tick = tick
        self._enabled = enabled
        self._interval = interval_seconds
        self._task: asyncio.Task[None] | None = None

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    async def start(self) -> None:
        if not self._enabled:
            logger.info("job alerts are off (JOB_ALERTS_ENABLED=false)")
            return
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name="job-alert-dispatcher")

    async def _run(self) -> None:
        while True:
            try:
                await self._tick()
            except Exception:
                # A failed tick is retried at the next one; the run itself is safe to
                # repeat (5.3), so nothing is lost.
                logger.exception("job alert tick failed")
            await asyncio.sleep(self._interval)

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
