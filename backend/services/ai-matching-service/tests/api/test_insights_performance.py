"""NFR 1 of skill-gap-insights (task 6.1): both insights routes at full size.

1,000 Eligible_Candidates and 500 Open_Jobs, with a stored result for every pair
(500,000 rows), generated inside Postgres. Then one INSIGHTS_REFRESH, and the
two routes over HTTP through the application's own wiring:
``GET /insights/me`` within 2 seconds and ``GET /admin/insights/skills`` within
3 seconds.

Marked ``performance`` and run only with ``RUN_PERFORMANCE_TESTS=1``, since
generating the rows takes far longer than the checks themselves:

    RUN_PERFORMANCE_TESTS=1 uv run pytest -m performance -s
"""

import os
import time
from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_community_stats, get_course_link_service, get_skill_insight_service
from app.main import create_app
from app.services.insights.community import CommunityStatsService
from app.wiring import MatchingPeers, community_stats, course_links, skill_insights
from tests.conftest import requires_db
from tests.fakes import FakeIdentity

pytestmark = [
    pytest.mark.integration,
    pytest.mark.performance,
    requires_db,
    pytest.mark.skipif(
        os.getenv("RUN_PERFORMANCE_TESTS") != "1",
        reason="set RUN_PERFORMANCE_TESTS=1 to run the insights performance check",
    ),
]

CANDIDATES = 1_000
JOBS = 500
CANDIDATE = {"Authorization": "Bearer candidate-token"}  # account "acc-candidate"
ADMIN = {"Authorization": "Bearer admin-token"}
VOCABULARY = "ARRAY['python','docker','kubernetes','sql','react','java','aws','terraform',"
VOCABULARY += "'go','typescript','postgresql','fastapi']"

# Each Job asks for three skills and wants a fourth; each Candidate shows four.
# Gaps are what a Job asks for that the Candidate does not show, as the scorer
# would store them.
SEED = [
    f"""
    INSERT INTO job_snapshot (job_id, version, status, title, company_name, location,
        description, required_skills, nice_to_have_skills, embedding, synced_at)
    SELECT 'perf-job-' || g, 1, 'Open', 'Performance job ' || g, 'Acme (invented)', 'Haifa',
        'Generated for the performance check.',
        ARRAY[v[1 + g % 12], v[1 + (g + 4) % 12], v[1 + (g + 7) % 12]],
        ARRAY[v[1 + (g + 2) % 12]],
        array_fill(0.01::real, ARRAY[1024])::vector, now()
    FROM generate_series(1, {JOBS}) AS g, (SELECT {VOCABULARY} AS v) AS vocabulary
    """,
    f"""
    INSERT INTO candidate_snapshot (record_id, account_identifier, lifecycle_state, eligible,
        facts_version_id, profile, facts, skills, search_text, embedding, notes_fingerprint,
        synced_at)
    SELECT 'perf-rec-' || g,
        CASE WHEN g = 1 THEN 'acc-candidate' ELSE 'perf-acc-' || g END,
        'Approved_Active', true, 'facts-v1', '{{}}'::jsonb, '{{}}'::jsonb,
        ARRAY[v[1 + g % 12], v[1 + (g * 5) % 12], v[1 + (g * 7 + 3) % 12], v[1 + (g + 9) % 12]],
        '', array_fill(0.01::real, ARRAY[1024])::vector, 'none', now()
    FROM generate_series(1, {CANDIDATES}) AS g, (SELECT {VOCABULARY} AS v) AS vocabulary
    """,
    """
    INSERT INTO match_result (id, record_id, job_id, score, band, explanation, components,
        facts_version_id, job_version, notes_fingerprint, stale, computed_at, failure_count)
    SELECT gen_random_uuid(), c.record_id, j.job_id, 40 + (hashtext(c.record_id || j.job_id) & 50),
        (ARRAY['Recommended', 'Possible_Fit', 'Stretch'])[1 + (hashtext(j.job_id) & 1) + 1]
            ::match_band,
        jsonb_build_object('gaps',
            COALESCE((SELECT jsonb_agg(jsonb_build_object('requirement', s,
                    'severity', 'required'))
                FROM unnest(j.required_skills) AS s WHERE NOT s = ANY(c.skills)), '[]'::jsonb)
            || COALESCE((SELECT jsonb_agg(jsonb_build_object('requirement', s,
                    'severity', 'nice_to_have'))
                FROM unnest(j.nice_to_have_skills) AS s WHERE NOT s = ANY(c.skills)),
                '[]'::jsonb)),
        '{"required": 30.0, "nice_to_have": 7.5, "semantic": 8.0, "evidence": 7.5}'::jsonb,
        'facts-v1', 1, 'none', false, now(), 0
    FROM candidate_snapshot AS c CROSS JOIN job_snapshot AS j
    WHERE c.record_id LIKE 'perf-rec-%' AND j.job_id LIKE 'perf-job-%'
    """,
]


@pytest.fixture
async def client(db_session: AsyncSession) -> AsyncIterator[AsyncClient]:
    app = create_app()
    app.state.identity_client = FakeIdentity()
    peers: MatchingPeers = app.state.matching
    overrides = app.dependency_overrides
    overrides[get_skill_insight_service] = lambda: skill_insights(db_session, peers)
    overrides[get_community_stats] = lambda: community_stats(db_session, peers)
    overrides[get_course_link_service] = lambda: course_links(db_session)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        yield http


async def _timed_get(client: AsyncClient, path: str, headers: dict[str, str]) -> float:
    # One warm-up call, so a cold import or connection is not counted.
    await client.get(path, headers=headers)
    started = time.perf_counter()
    response = await client.get(path, headers=headers)
    elapsed = time.perf_counter() - started
    assert response.status_code == 200, response.text
    return elapsed


async def test_both_insights_routes_answer_in_time_at_full_size(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    started = time.perf_counter()
    for statement in SEED:
        await db_session.execute(text(statement))
    await db_session.commit()
    seeded = time.perf_counter() - started
    rows = await db_session.scalar(
        text("SELECT count(*) FROM match_result WHERE record_id LIKE 'perf-rec-%'")
    )
    assert rows == CANDIDATES * JOBS

    started = time.perf_counter()
    run = await CommunityStatsService(db_session, threshold=5).refresh()
    refreshed = time.perf_counter() - started
    assert run.open_jobs >= JOBS and run.eligible_candidates >= CANDIDATES

    own = await _timed_get(client, "/insights/me?lang=en", CANDIDATE)
    community = await _timed_get(client, "/admin/insights/skills?lang=en", ADMIN)
    print(
        f"\nseed {seeded:.1f} s, refresh {refreshed:.1f} s, "
        f"/insights/me {own:.3f} s, /admin/insights/skills {community:.3f} s"
    )

    payload = (await client.get("/insights/me", headers=CANDIDATE)).json()
    assert payload["status"] == "ok" and payload["open_jobs"] >= JOBS
    assert payload["skills"], "the generated Candidate should have gaps"
    assert own < 2.0, own
    assert community < 3.0, community
