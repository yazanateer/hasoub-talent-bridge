"""NFR 1.1 of job-alerts (task 5.2): one Alert_Run at full size within 15 minutes.

5,000 Eligible_Candidates and 500 Open_Jobs, generated inside Postgres. Each
candidate has five Recommended Matches and twenty others, so discovery filters a
realistic table (125,000 rows). The run uses the real notifier (template rendering
and the SQL delivery store); only the peers (applied jobs, contacts, the mail
sender) are in-memory fakes. Concurrency is 1, because every session here is the
one rolled-back test session; production sends in parallel, so it is faster.

Marked ``slow`` and ``performance``; it runs only with ``RUN_PERFORMANCE_TESTS=1``:

    RUN_PERFORMANCE_TESTS=1 uv run pytest -m slow -s
"""

import os
import time
from datetime import UTC, date, datetime

import pytest
from shared.email.engine import DeliveryEngine
from shared.email.interface import OutcomeKind, SendOutcome
from shared.email.messages import RenderedMessage
from shared.email.templates import TemplateRenderer
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.identity import Contact
from app.services.email_delivery import SqlDeliveryStore
from app.services.job_alert_email import JobAlertNotifier
from app.services.job_alert_run import JobAlertRunService
from tests.conftest import requires_db
from tests.fakes import FakeAppliedJobs, FakeIdentity, sessions_for

pytestmark = [
    pytest.mark.integration,
    pytest.mark.performance,
    pytest.mark.slow,
    requires_db,
    pytest.mark.skipif(
        os.getenv("RUN_PERFORMANCE_TESTS") != "1",
        reason="set RUN_PERFORMANCE_TESTS=1 to run the job alert performance check",
    ),
]

CANDIDATES = 5_000
JOBS = 500
RECOMMENDED_EACH = 5
OTHERS_EACH = 20
LIMIT_SECONDS = 15 * 60
DAY = date(2099, 3, 1)

SEED = [
    f"""
    INSERT INTO job_snapshot (job_id, version, status, title, company_name, location,
        description, required_skills, nice_to_have_skills, embedding, synced_at)
    SELECT 'perf-alert-job-' || g, 1, 'Open', 'Performance job ' || g, 'Acme (invented)',
        'Haifa', '', ARRAY['python'], ARRAY['docker'],
        array_fill(0.01::real, ARRAY[1024])::vector, now()
    FROM generate_series(1, {JOBS}) AS g
    """,
    f"""
    INSERT INTO candidate_snapshot (record_id, account_identifier, lifecycle_state, eligible,
        facts_version_id, profile, facts, skills, search_text, embedding, notes_fingerprint,
        synced_at)
    SELECT 'perf-alert-rec-' || g, 'perf-alert-acc-' || g, 'Approved_Active', true,
        'facts-v1', '{{}}'::jsonb, '{{}}'::jsonb, ARRAY['python'], '',
        array_fill(0.01::real, ARRAY[1024])::vector, 'none', now()
    FROM generate_series(1, {CANDIDATES}) AS g
    """,
    # Candidate c matches jobs ((c + k * 37) mod JOBS) + 1, k = 0 .. 24: the first five
    # Recommended, the rest Possible_Fit, all distinct per candidate.
    f"""
    INSERT INTO match_result (id, record_id, job_id, score, band, explanation, components,
        facts_version_id, job_version, notes_fingerprint, stale, computed_at, failure_count)
    SELECT gen_random_uuid(), 'perf-alert-rec-' || c,
        'perf-alert-job-' || (((c + k * 37) % {JOBS}) + 1),
        CASE WHEN k < {RECOMMENDED_EACH} THEN 90 - k ELSE 60 END,
        CASE WHEN k < {RECOMMENDED_EACH} THEN 'Recommended' ELSE 'Possible_Fit' END
            ::match_band,
        '{{}}'::jsonb, '{{}}'::jsonb, 'facts-v1', 1, 'none', false, now(), 0
    FROM generate_series(1, {CANDIDATES}) AS c,
        generate_series(0, {RECOMMENDED_EACH + OTHERS_EACH - 1}) AS k
    """,
]


class CountingSink:
    """The mail sender: accepts every message and counts it."""

    name = "counting"

    def __init__(self) -> None:
        self.count = 0

    async def send(self, message: RenderedMessage) -> SendOutcome:
        self.count += 1
        return SendOutcome(OutcomeKind.SENT, "counted")


async def test_one_run_for_five_thousand_candidates_within_fifteen_minutes(
    db_session: AsyncSession,
) -> None:
    started = time.perf_counter()
    for statement in SEED:
        await db_session.execute(text(statement))
    await db_session.commit()
    seeded = time.perf_counter() - started

    identity = FakeIdentity()
    for n in range(1, CANDIDATES + 1):
        identity.contacts[f"perf-alert-acc-{n}"] = Contact(
            email=f"perf-{n}@example.org", locale=("en", "ar", "he")[n % 3]
        )
    applied = FakeAppliedJobs()
    # Every tenth candidate applied to one of their Recommended jobs.
    for n in range(10, CANDIDATES + 1, 10):
        applied.applied[f"perf-alert-acc-{n}"] = {f"perf-alert-job-{(n % JOBS) + 1}"}
    sink = CountingSink()
    sessions = sessions_for(db_session)
    engine = DeliveryEngine(
        sender=sink,
        renderer=TemplateRenderer(),
        store=SqlDeliveryStore(sessions),  # type: ignore[arg-type]
        max_attempts=3,
        dedup_window_seconds=600,
    )
    notifier = JobAlertNotifier(
        engine,
        link_base_url="http://localhost:5173",
        link_secret="perf-secret",
        link_ttl_days=90,
        clock=lambda: datetime(2099, 3, 1, 7, tzinfo=UTC),
    )
    service = JobAlertRunService(
        sessions, applied=applied, contacts=identity, sender=notifier, concurrency=1
    )

    started = time.perf_counter()
    outcome = await service.run(DAY)
    elapsed = time.perf_counter() - started
    print(
        f"\nseed {seeded:.1f} s, run {elapsed:.1f} s: discovered {outcome.discovered}, "
        f"sent {outcome.sent}, skipped {outcome.skipped}, failed {outcome.failed}"
    )

    assert outcome.discovered == CANDIDATES * RECOMMENDED_EACH
    assert outcome.sent == CANDIDATES == sink.count
    assert outcome.failed == 0 and outcome.skipped == 0
    assert elapsed < LIMIT_SECONDS, elapsed
