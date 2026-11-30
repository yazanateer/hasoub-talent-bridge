"""Run a piece of periodic work once, under a PostgreSQL advisory lock (infra-baseline 2.10).

A scheduled run (EventBridge Scheduler starting ``python -m app.cli <command>``) and a
manual one may overlap; the second finds the lock taken and does nothing. The lock
is a session lock: it belongs to the connection that took it, so it is released on
that same connection before the session ends, as ai-matching's job alert run does.
Ending the session first would return the connection to the pool still holding the
lock, and a release on another connection would do nothing.
"""

import logging
from collections.abc import Awaitable, Callable

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)

# One key per kind of work; a 64-bit value read from eight ASCII bytes.
EXPIRY_SWEEP_LOCK_KEY = int.from_bytes(b"jobexpry", "big", signed=True)


async def run_locked[T](
    sessions: async_sessionmaker[AsyncSession], key: int, work: Callable[[], Awaitable[T]]
) -> T | None:
    """``work()`` under the advisory lock ``key``; ``None`` if another run holds it."""
    async with sessions() as lock:
        if not await lock.scalar(select(func.pg_try_advisory_lock(key))):
            await lock.rollback()
            return None
        try:
            return await work()
        finally:
            await _release(lock, key)


async def _release(lock: AsyncSession, key: int) -> None:
    """Release ``key`` on the connection that holds it, or close that connection."""
    try:
        await lock.scalar(select(func.pg_advisory_unlock(key)))
        await lock.commit()
    except Exception:
        # Closing the connection releases every lock it holds; never leave one behind.
        logger.exception("run lock %s not released; closing its connection", key)
        connection = await lock.connection()
        await connection.invalidate()
