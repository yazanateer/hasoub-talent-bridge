"""The reconciler's periodic loop; no database needed."""

import asyncio
from typing import Any, cast

from sqlalchemy.ext.asyncio import AsyncSession

from app.worker.reconciler import Reconciler, ReconcileReport
from tests.fakes import FakeCandidateWorld, FakeJobs, sessions_for


class CountingReconciler(Reconciler):
    def __init__(self, interval_seconds: int, fail_first: bool = False) -> None:
        world = FakeCandidateWorld()
        super().__init__(
            sessions=sessions_for(cast(AsyncSession, None)),
            tasks=cast(Any, None),
            profiles=world.profiles,
            notes=world.notes,
            jobs=FakeJobs(),
            interval_seconds=interval_seconds,
            max_attempts=3,
        )
        self.passes = 0
        self.fail_first = fail_first

    async def run_once(self) -> ReconcileReport:
        self.passes += 1
        if self.fail_first and self.passes == 1:
            raise ConnectionError("an owner is down")
        return ReconcileReport(full=self.passes == 1)


async def test_an_interval_of_zero_disables_the_loop() -> None:
    reconciler = CountingReconciler(interval_seconds=0)

    await reconciler.start()
    await asyncio.sleep(0.02)
    await reconciler.stop()

    assert reconciler.passes == 0


async def test_the_loop_runs_a_pass_at_once_and_stops_on_request() -> None:
    reconciler = CountingReconciler(interval_seconds=3600)

    await reconciler.start()
    await reconciler.start()  # a second start does not start a second loop
    await asyncio.sleep(0.02)
    await reconciler.stop()
    passes = reconciler.passes
    await asyncio.sleep(0.02)

    assert passes == 1 and reconciler.passes == 1
    await reconciler.stop()  # stopping twice is fine


async def test_a_failing_pass_does_not_end_the_loop(monkeypatch: Any) -> None:
    reconciler = CountingReconciler(interval_seconds=1, fail_first=True)
    real_sleep = asyncio.sleep

    async def short_sleep(_: float) -> None:
        await real_sleep(0.005)

    monkeypatch.setattr("app.worker.reconciler.asyncio.sleep", short_sleep)
    await reconciler.start()
    await real_sleep(0.05)
    await reconciler.stop()

    assert reconciler.passes >= 2
