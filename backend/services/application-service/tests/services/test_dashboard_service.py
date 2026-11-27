"""ApplicationDashboardService re-checks the role on its own (7.1, NFR 2.1)."""

import pytest

from app.services.dashboard import ApplicationDashboardService
from app.services.errors import Forbidden
from tests.fakes import FakeCandidateClient, FakeJobClient, SettableClock, candidate, referrer


class _NoDb:
    def __getattr__(self, name: str) -> object:
        raise AssertionError(f"database touched: {name}")


@pytest.mark.parametrize("session", [candidate(), referrer()])
async def test_non_admin_is_refused_before_any_read(session: object) -> None:
    jobs, candidates = FakeJobClient(), FakeCandidateClient()
    service = ApplicationDashboardService(
        _NoDb(),  # type: ignore[arg-type]
        jobs,
        candidates,
        SettableClock(),
        14,
    )
    with pytest.raises(Forbidden):
        await service.attention_applications(session=session)  # type: ignore[arg-type]
    with pytest.raises(Forbidden):
        await service.status_counts(session=session)  # type: ignore[arg-type]
    assert jobs.batch_calls == [] and candidates.lookup_calls == []
