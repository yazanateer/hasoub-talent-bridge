"""The candidate parts of the Home_Dashboard answer within 2 seconds at the 95th
percentile with 5,000 candidate records (admin-dashboard-and-analytics NFR 1.1).
Marked ``slow``; needs ``DATABASE_URL``."""

import statistics
import time
import uuid
from collections.abc import AsyncIterator, Mapping, Sequence
from datetime import UTC, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_candidate_activity_source, get_clock, get_current_session
from app.core.config import get_settings
from app.db.session import get_session
from app.main import create_app
from app.models.candidate_record import CandidateRecord
from app.models.candidate_timeline import CandidateTimelineEntry
from app.models.enums import LifecycleState, TimelineEventType
from tests.conftest import requires_db
from tests.factories import ADMIN, settings

pytestmark = [pytest.mark.integration, pytest.mark.slow, requires_db]

RECORDS = 5_000
REQUESTS = 45
NOW = datetime(2026, 11, 28, 10, 0, tzinfo=UTC)
STATES = list(LifecycleState)


class NoActivity:
    async def last_activity(self, account_ids: Sequence[str]) -> Mapping[str, datetime]:
        return {}


@pytest.fixture
async def client(db_session: AsyncSession) -> AsyncIterator[AsyncClient]:
    app = create_app()

    async def session_override() -> AsyncIterator[AsyncSession]:
        yield db_session

    app.dependency_overrides[get_session] = session_override
    app.dependency_overrides[get_settings] = lambda: settings()
    app.dependency_overrides[get_clock] = lambda: lambda: NOW
    app.dependency_overrides[get_candidate_activity_source] = NoActivity
    app.dependency_overrides[get_current_session] = lambda: ADMIN
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def test_home_dashboard_routes_p95_under_two_seconds(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    records = []
    entries = []
    for n in range(RECORDS):
        record_id = uuid.uuid4()
        state = STATES[n % len(STATES)]
        records.append(
            {
                "id": record_id,
                "account_identifier": str(uuid.uuid4()),
                "is_current": True,
                "full_name": f"Perf {n}",
                "contact_email": f"perf{n}@example.com",
                "phone_number": "+972500000000",
                "location": "Haifa",
                "years_experience": 2,
                "lifecycle_state": state,
                "created_at": NOW - timedelta(days=90),
            }
        )
        entries.append(
            {
                "id": uuid.uuid4(),
                "seq": 1,
                "record_id": record_id,
                "event_type": TimelineEventType.REGISTERED,
                "to_state": state,
                "actor_id": "admin-1",
                "created_at": NOW - timedelta(days=n % 60),
            }
        )
    for start in range(0, RECORDS, 1_000):
        await db_session.execute(insert(CandidateRecord), records[start : start + 1_000])
        await db_session.execute(insert(CandidateTimelineEntry), entries[start : start + 1_000])
    await db_session.commit()

    paths = [
        "/admin/dashboard/queue/registered",
        "/admin/dashboard/attention/candidates",
        "/admin/dashboard/today",
    ]
    timings: list[float] = []
    for i in range(REQUESTS):
        started = time.perf_counter()
        response = await client.get(paths[i % len(paths)])
        timings.append(time.perf_counter() - started)
        assert response.status_code == 200, response.text
    p95 = statistics.quantiles(timings, n=20)[-1]
    assert p95 < 2.0, f"p95 {p95:.3f}s"
