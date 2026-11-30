"""When reminder dispatch runs: a replaceable trigger behind one interface.

A trigger only calls ``tick``; every decision lives in ReminderDispatcher, so
swapping the local interval for a cloud scheduler changes no business logic, and
ManualTrigger exercises the identical path (one-on-one-scheduling 15.7). With
``scheduled`` (infra-baseline 2.9) the process runs no loop: EventBridge Scheduler
starts ``python -m app.cli reminders-run``, which calls the same ``dispatch_due``
once under an advisory lock. No implementation here contacts AWS.
"""

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from typing import Protocol

from app.core.config import KNOWN_REMINDER_TRIGGERS, Settings

logger = logging.getLogger(__name__)

Tick = Callable[[], Awaitable[object]]


class ReminderTriggerConfigError(RuntimeError):
    """REMINDER_TRIGGER is unknown; the service must not start."""


class ReminderTrigger(Protocol):
    async def start(self, tick: Tick) -> None: ...

    async def stop(self) -> None: ...


class LocalIntervalTrigger:
    """In-process: ticks immediately at start (missed Reminders after downtime, 8.7),
    then every ``interval_seconds``."""

    def __init__(self, interval_seconds: float) -> None:
        self._interval = interval_seconds
        self._task: asyncio.Task[None] | None = None

    async def start(self, tick: Tick) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(tick), name="reminder-trigger")

    async def _run(self, tick: Tick) -> None:
        while True:
            try:
                await tick()
            except Exception:  # the dispatcher never raises; keep ticking regardless
                logger.exception("reminder tick failed")
            await asyncio.sleep(self._interval)

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None


class ManualTrigger:
    """Test double: ``await trigger.fire()`` runs one tick."""

    def __init__(self) -> None:
        self._tick: Tick | None = None

    async def start(self, tick: Tick) -> None:
        self._tick = tick

    async def stop(self) -> None:
        self._tick = None

    async def fire(self) -> None:
        if self._tick is None:
            raise RuntimeError("the trigger has not been started")
        await self._tick()


class DisabledTrigger:
    """REMINDER_TRIGGER=disabled: no Reminder is dispatched by this process."""

    async def start(self, tick: Tick) -> None:
        logger.info("reminder trigger disabled; no reminders are dispatched")

    async def stop(self) -> None:
        return None


class ScheduledTrigger:
    """REMINDER_TRIGGER=scheduled: the cloud scheduler runs ``reminders-run``; no loop here."""

    async def start(self, tick: Tick) -> None:
        logger.info("reminders run on a schedule (python -m app.cli reminders-run); no loop")

    async def stop(self) -> None:
        return None


def build_reminder_trigger(settings: Settings) -> ReminderTrigger:
    """Select by REMINDER_TRIGGER; an unknown value fails startup naming the setting."""
    name = settings.reminder_trigger.strip().lower()
    if name == "local":
        return LocalIntervalTrigger(settings.reminder_poll_interval_seconds)
    if name == "disabled":
        return DisabledTrigger()
    if name == "scheduled":
        return ScheduledTrigger()
    raise ReminderTriggerConfigError(
        f"REMINDER_TRIGGER={settings.reminder_trigger!r} is not known; "
        f"expected one of: {', '.join(KNOWN_REMINDER_TRIGGERS)}"
    )
