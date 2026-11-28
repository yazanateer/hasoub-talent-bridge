"""The application parts of the Home_Dashboard answer within 2 seconds at the 95th
percentile with 20,000 applications (admin-dashboard-and-analytics NFR 1.1).
Marked ``slow``; needs ``DATABASE_URL``."""

import statistics
import time
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import insert

from app.models.application import Application
from app.models.enums import ApplicationStatus
from app.services.session import Role
from tests.conftest import Api, requires_db

pytestmark = [pytest.mark.integration, pytest.mark.slow, requires_db]

APPLICATIONS = 20_000
JOBS = 500
REQUESTS = 40
S = ApplicationStatus
STATUSES = [S.INTERESTED, S.SUBMITTED, S.INTERVIEWING, S.OFFER, S.REJECTED, S.STALE]


async def test_home_dashboard_routes_p95_under_two_seconds(api: Api) -> None:
    now = api.env.clock()
    jobs = [uuid.uuid4() for _ in range(JOBS)]
    rows = [
        {
            "id": uuid.uuid4(),
            "candidate_account_id": uuid.uuid4(),
            "job_id": jobs[n % JOBS],
            "status": STATUSES[n % len(STATUSES)],
            "created_at": now - timedelta(days=60),
            # One in twenty has been waiting long enough to need attention.
            "status_changed_at": now - timedelta(days=30 if n % 20 == 0 else 1),
            "submission_marker_at": now - timedelta(days=60) if n % 2 else None,
        }
        for n in range(APPLICATIONS)
    ]
    async with api.env.sessionmaker() as db:
        for start in range(0, APPLICATIONS, 2_000):
            await db.execute(insert(Application), rows[start : start + 2_000])
        await db.commit()
    hl = api.sign_in(Role.HL_ADMIN)

    timings: list[float] = []
    for i in range(REQUESTS):
        path = (
            "/admin/dashboard/attention/applications"
            if i % 2 == 0
            else "/admin/dashboard/analytics/applications"
        )
        started = time.perf_counter()
        response = await api.client.get(path, headers=hl)
        timings.append(time.perf_counter() - started)
        assert response.status_code == 200
    p95 = statistics.quantiles(timings, n=20)[-1]
    assert p95 < 2.0, f"p95 {p95:.3f}s"
