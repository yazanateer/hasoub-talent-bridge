"""When the expiry sweep runs: a replaceable trigger behind one interface.

A trigger only calls ``tick``; every decision lives in ExpiryService, so a cloud
scheduler replaces the local interval without touching business logic. With
``scheduled`` (infra-baseline 2.10) the process runs no loop: EventBridge Scheduler
starts ``python -m app.cli expiry-sweep-run``, which calls the same ``run_once`` once
under an advisory lock. No implementation here contacts AWS.
"""

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from typing import Protocol

from app.core.config import KNOWN_EXPIRY_SWEEP_TRIGGERS, JobServiceConfigError, Settings

logger = logging.getLogger(__name__)

Tick = Callable[[], Awaitable[object]]


class ExpiryTrigger(Protocol):
    async def start(self, tick: Tick) -> None: ...

    async def stop(self) -> None: ...


class LocalIntervalExpiryTrigger:
    """In-process: ticks at start (heals downtime), then every ``interval_seconds``."""

    def __init__(self, interval_seconds: float) -> None:
        self._interval = interval_seconds
        self._task: asyncio.Task[None] | None = None

    async def start(self, tick: Tick) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(tick), name="expiry-sweep")

    async def _run(self, tick: Tick) -> None:
        while True:
            try:
                await tick()
            except Exception:  # keep sweeping; a failed tick is retried next interval
                logger.exception("expiry sweep tick failed")
            await asyncio.sleep(self._interval)

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None


class DisabledExpiryTrigger:
    """EXPIRY_SWEEP_TRIGGER=disabled: this process never sweeps."""

    async def start(self, tick: Tick) -> None:
        logger.info("expiry sweep disabled in this process")

    async def stop(self) -> None:
        return None


class ScheduledExpiryTrigger:
    """EXPIRY_SWEEP_TRIGGER=scheduled: the cloud scheduler runs ``expiry-sweep-run``."""

    async def start(self, tick: Tick) -> None:
        logger.info("expiry sweep runs on a schedule (python -m app.cli expiry-sweep-run)")

    async def stop(self) -> None:
        return None


class ManualExpiryTrigger:
    """Test double: ``await trigger.tick()`` runs one sweep through the same path."""

    def __init__(self) -> None:
        self._tick: Tick | None = None

    async def start(self, tick: Tick) -> None:
        self._tick = tick

    async def stop(self) -> None:
        self._tick = None

    async def tick(self) -> object:
        if self._tick is None:
            raise RuntimeError("the trigger has not been started")
        return await self._tick()


def build_expiry_trigger(settings: Settings) -> ExpiryTrigger:
    """Select by EXPIRY_SWEEP_TRIGGER; an unknown value fails startup."""
    name = settings.expiry_sweep_trigger.strip().lower()
    if name == "local":
        return LocalIntervalExpiryTrigger(settings.expiry_sweep_interval_seconds)
    if name == "disabled":
        return DisabledExpiryTrigger()
    if name == "scheduled":
        return ScheduledExpiryTrigger()
    raise JobServiceConfigError(
        f"EXPIRY_SWEEP_TRIGGER={settings.expiry_sweep_trigger!r} is not known; "
        f"expected one of: {', '.join(KNOWN_EXPIRY_SWEEP_TRIGGERS)}"
    )
