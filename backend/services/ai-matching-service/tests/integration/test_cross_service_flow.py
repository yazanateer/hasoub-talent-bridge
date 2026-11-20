"""candidate-service and ai-matching-service end to end, over real HTTP (task 19.1).

A candidate uploads a CV, it is parsed by ai-matching-service and confirmed in
candidate-service, which tells ai-matching-service (C3); the match worker pulls the
confirmed profile (C1), scores it against every fixture job, and the Candidate and an
HL_Admin read the stored results. An HL_Admin recommends below the Recommended band
(409, then the confirmation), and the override reaches the candidate's timeline in
candidate-service (C6). The privacy invariants are checked across the boundary: an
unconfirmed candidate is never found (PRD A1), human-only note text never matches and
is nowhere in ai-matching-service's database (PRD A5), and no contact detail arrives.

Opt-in, because it creates databases: see ``cross_service.py``. Both services run with
the local providers and no network to any external provider.
"""

import uuid
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.schemas.matching import is_self_safe
from tests.fixtures.documents import pdf_with_text
from tests.integration.cross_service import (
    ADMIN_TOKEN,
    CANDIDATE_TOKEN,
    INTERNAL_KEY,
    JOB_ADMIN_TOKEN,
    Stack,
    auth,
    eventually,
    requires_stack,
    running_stack,
)

pytestmark = [pytest.mark.integration, requires_stack]

OPEN_FIXTURE_JOBS = 7  # app/fixtures/jobs.json: eight jobs, one of them Closed
CV_EMAIL = "layla.haddad@example.com"
CONTACT_EMAIL = "layla.contact@example.com"
CONTACT_PHONE = "+972501234567"
CV = pdf_with_text(
    [
        "Layla Haddad (invented)",
        CV_EMAIL,
        "Skills: Python, SQL, Git, Docker, FastAPI, PostgreSQL",
    ]
)


async def _bring_up(stack: Stack) -> tuple[str, str]:
    """Seed two candidates, start both services; the ids of the first and of the unconfirmed one."""
    layla = await stack.insert_candidate(
        account="acc-layla",
        name="Layla Haddad (invented)",
        email=CONTACT_EMAIL,
        phone=CONTACT_PHONE,
        key_skills=["Python", "SQL"],
    )
    # Lists Python and Docker on paper and never confirms a CV (PRD A1).
    unconfirmed = await stack.insert_candidate(
        account="acc-omar",
        name="Omar Unconfirmed (invented)",
        email="omar.unconfirmed@example.com",
        phone="+972507654321",
        key_skills=["Python", "Docker"],
    )
    stack.start("candidate")
    await stack.wait_live("candidate")
    stack.start("ai")
    await stack.wait_live("ai")
    # The first reconcile pass loads the fixture jobs; no event is needed (7.2, 8.2).
    await eventually(
        lambda: _count(stack, "job_snapshot", OPEN_FIXTURE_JOBS), "the fixture jobs to be synced"
    )
    return layla, unconfirmed


async def _count(stack: Stack, table: str, expected: int) -> bool:
    return bool(await stack.ai_value(f"SELECT count(*) = {int(expected)} FROM {table}"))


async def _confirm_cv(stack: Stack, client: httpx.AsyncClient) -> None:
    uploaded = await client.post(
        f"{stack.candidate_url}/candidates/me/cv",
        files={"file": ("cv.pdf", CV, "application/pdf")},
        headers=auth(CANDIDATE_TOKEN),
    )
    assert uploaded.status_code == 201, uploaded.text
    version = uploaded.json()["id"]

    async def parsed() -> bool:
        document = (
            await client.get(
                f"{stack.candidate_url}/candidates/me/cv", headers=auth(CANDIDATE_TOKEN)
            )
        ).json()
        current = next(v for v in document["versions"] if v["is_current"])
        assert current["parse_status"] != "Failed", stack.log_tail("ai")
        return bool(current["parse_status"] == "Parsed")

    await eventually(parsed, "ai-matching-service to parse the CV and report back")
    confirmed = await client.post(
        f"{stack.candidate_url}/candidates/me/cv/versions/{version}/confirm",
        json={"corrections": {}},
        headers=auth(CANDIDATE_TOKEN),
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["parse_status"] == "Confirmed"


async def _own_matches(stack: Stack, client: httpx.AsyncClient) -> list[dict[str, Any]]:
    response = await client.get(f"{stack.ai_url}/matches/me", headers=auth(CANDIDATE_TOKEN))
    assert response.status_code == 200, response.text
    body = response.json()
    return body if isinstance(body, list) else []


async def test_confirmed_cv_to_scored_matches_to_recommendation_and_timeline(
    tmp_path: Path,
) -> None:
    async with running_stack(tmp_path) as stack, httpx.AsyncClient(timeout=30) as client:
        layla, unconfirmed = await _bring_up(stack)
        ai, admin = stack.ai_url, auth(ADMIN_TOKEN)

        # Before a CV is confirmed there is nothing to show, and the answer says why (1.9).
        before = await client.get(f"{ai}/matches/me", headers=auth(CANDIDATE_TOKEN))
        assert before.json() == {"status": "cv_not_confirmed"}, stack.log_tail("ai")

        # Confirm in candidate-service -> C3 -> task -> C1 -> a result for every open job (7.1).
        await _confirm_cv(stack, client)

        async def scored() -> list[dict[str, Any]] | None:
            matches = await _own_matches(stack, client)
            return matches if len(matches) == OPEN_FIXTURE_JOBS else None

        matches = await eventually(scored, "a score for every open fixture job")
        assert all(m["stale"] is False for m in matches)
        assert all(is_self_safe(m) for m in matches)
        assert all("components" not in m["explanation"] for m in matches)
        assert [m["score"] for m in matches] == sorted((m["score"] for m in matches), reverse=True)
        guidance = await client.get(f"{ai}/guidance/me", headers=auth(CANDIDATE_TOKEN))
        assert guidance.status_code == 200 and guidance.json()["items"], guidance.text

        # No contact detail crossed the boundary: not the registration's, not the CV's (NFR 1.3).
        leaked = await stack.ai_value(
            """SELECT count(*) FROM candidate_snapshot WHERE
               (profile::text || facts::text || search_text) ILIKE ANY($1)""",
            [f"%{CONTACT_EMAIL}%", f"%{CV_EMAIL}%", f"%{CONTACT_PHONE}%", "%@example.com%"],
        )
        assert leaked == 0

        # The HL_Admin's views of the same stored results.
        per_candidate = await client.get(f"{ai}/admin/candidates/{layla}/matches", headers=admin)
        assert per_candidate.status_code == 200
        rows = per_candidate.json()
        assert len(rows) == OPEN_FIXTURE_JOBS and all(
            "components" in r["explanation"] for r in rows
        )
        weakest = min(rows, key=lambda r: r["score"])
        assert weakest["band"] != "Recommended", "the fixture set must offer a below-band job"
        job_id = weakest["job"]["job_id"]
        ranking = await client.get(f"{ai}/admin/jobs/{job_id}/ranking", headers=admin)
        assert [row["record_id"] for row in ranking.json()] == [layla]
        # A score is only ever shown to the Candidate who owns it.
        assert (
            await client.get(f"{ai}/admin/jobs/{job_id}/ranking", headers=auth(CANDIDATE_TOKEN))
        ).status_code == 403

        # Search: filter, list and rank; the unconfirmed candidate is in none (PRD A1, 5.9).
        for body, intent in (
            ({"filters": {"skills": ["python"]}}, "filter"),
            ({"query": "Which candidates know Docker?"}, "list"),
            ({"query": "backend developer with Python and FastAPI experience"}, "rank"),
        ):
            found = await client.post(f"{ai}/admin/search", json=body, headers=admin)
            assert found.status_code == 200, found.text
            page = found.json()
            assert page["intent"] == intent, body
            assert [hit["record_id"] for hit in page["items"]] == [layla], body
        assert (
            unconfirmed
            not in (
                await client.post(f"{ai}/admin/search", json={"query": "Omar"}, headers=admin)
            ).text
        )

        # Below the band: 409 with the score and nothing written, then the confirmation (4.4, 4.5).
        url = f"{ai}/admin/jobs/{job_id}/shortlist"
        refused = await client.post(url, json={"record_id": layla}, headers=admin)
        assert refused.status_code == 409
        detail = refused.json()["error"]["detail"]
        assert detail["score"] == weakest["score"] and detail["band"] == weakest["band"]
        assert await stack.ai_value("SELECT count(*) FROM override_log") == 0
        for _ in range(2):  # the second request changes nothing
            done = await client.post(
                url, json={"record_id": layla, "confirm_below_threshold": True}, headers=admin
            )
            assert done.status_code == 201 and done.json()["override"] is True
        assert await stack.ai_value("SELECT count(*) FROM override_log") == 1
        assert await stack.ai_value("SELECT count(*) FROM job_shortlist") == 1

        # C6: the override is on the candidate's timeline, once, as candidate-service shows it.
        async def timeline() -> list[dict[str, Any]] | None:
            file = await client.get(
                f"{stack.candidate_url}/admin/candidates/{layla}/file", headers=admin
            )
            assert file.status_code == 200, file.text
            entries = [
                e
                for e in file.json()["timeline"]
                if e["event_type"] == "match_override_recommended"
            ]
            return entries or None

        entries = await eventually(timeline, "the override on the candidate's timeline")
        assert len(entries) == 1
        assert entries[0]["actor_id"] == "acc-admin"
        assert entries[0]["detail"]["job_id"] == job_id
        assert (entries[0]["detail"]["score"], entries[0]["detail"]["band"]) == (
            detail["score"],
            detail["band"],
        )
        # ... and never on the Candidate's own view of their file (3.7).
        own = await client.get(
            f"{stack.candidate_url}/candidates/me/file", headers=auth(CANDIDATE_TOKEN)
        )
        assert own.status_code == 200 and "match_override" not in own.text

        # Every model call was logged by purpose and ids, without the candidate's data (8.4).
        invocations = await stack.ai_rows(
            "SELECT purpose, input_ids::text AS ids FROM model_invocation"
        )
        assert invocations and not any("Layla" in r["ids"] or "@" in r["ids"] for r in invocations)


async def test_human_only_note_text_never_reaches_ai_matching(tmp_path: Path) -> None:
    """PRD A5: not searchable, and not in any table of ai-matching-service."""
    human_marker, ai_marker = "ZEBRAXQ", "QUOKKAZ"
    async with running_stack(tmp_path) as stack, httpx.AsyncClient(timeout=30) as client:
        layla, _ = await _bring_up(stack)
        admin = auth(ADMIN_TOKEN)
        await _confirm_cv(stack, client)

        async def scored() -> bool:
            return len(await _own_matches(stack, client)) == OPEN_FIXTURE_JOBS

        await eventually(scored, "a score for every open fixture job")

        for tier, marker in (("Human_Only", human_marker), ("AI_Usable", ai_marker)):
            note = await client.post(
                f"{stack.candidate_url}/admin/candidates/{layla}/notes",
                json={"tier": tier, "body": f"{marker} showed leadership at the meetup"},
                headers=admin,
            )
            assert note.status_code == 201, note.text

        # Make ai-matching-service read the candidate again after the notes exist.
        done_before = await stack.ai_value("SELECT count(*) FROM match_task WHERE status = 'done'")
        event = await client.post(
            f"{stack.ai_url}/internal/profile-events",
            json={"record_id": layla},
            headers={"X-Internal-Key": INTERNAL_KEY},
        )
        assert event.status_code == 202

        async def resynced() -> bool:
            done = await stack.ai_value("SELECT count(*) FROM match_task WHERE status = 'done'")
            return bool(done > done_before)

        await eventually(resynced, "the candidate to be read again")

        for marker in (human_marker, ai_marker):
            found = await client.post(
                f"{stack.ai_url}/admin/search", json={"query": marker}, headers=admin
            )
            assert found.status_code == 200
            assert found.json()["no_match"] is True and found.json()["items"] == [], marker
        # Nowhere in the database: snapshots, results, guidance, tasks or the invocation log.
        tables = (
            "candidate_snapshot", "match_result", "cv_guidance", "job_shortlist",
            "override_log", "match_task", "model_invocation",
        )  # fmt: skip
        for table in tables:
            hits = await stack.ai_value(
                f"SELECT count(*) FROM {table} t WHERE t::text ~* $1", f"{human_marker}|{ai_marker}"
            )
            assert hits == 0, f"a note's text is in {table}"
        assert uuid.UUID(layla)  # the record exists in both services under one identifier


async def test_jobs_come_from_the_real_job_service_and_its_changes_are_noticed(
    tmp_path: Path,
) -> None:
    """C4 against job-service as it is: an edit is re-scored, a paused job stops being open.

    job-service sends no event (C5 is optional), so everything here is found by the
    reconciler, which compares every open job on each pass (2 s in this test).
    """
    async with (
        running_stack(tmp_path, job_service=True) as stack,
        httpx.AsyncClient(timeout=30) as client,
    ):
        await stack.insert_candidate(
            account="acc-layla",
            name="Layla Haddad (invented)",
            email=CONTACT_EMAIL,
            phone=CONTACT_PHONE,
            key_skills=["Python", "SQL"],
        )
        stack.start("candidate")
        stack.start("job")
        await stack.wait_live("candidate")
        await stack.wait_live("job")
        admin = auth(JOB_ADMIN_TOKEN)
        created = await client.post(
            f"{stack.job_url}/admin/jobs",
            json={
                "title": "Backend Engineer",
                "company_name": "Acme (invented)",
                "location": "Haifa",
                "is_remote": False,
                "employment_type": "Full_Time",
                "seniority": "Junior",
                "description": "Build and run REST services in Python.",
                "required_skills": ["python", "sql", "git", "rest api"],
                "nice_to_have_skills": ["docker"],
                "application_link": "https://example.com/apply",
                "expiry_date": (date.today() + timedelta(days=30)).isoformat(),
            },
            headers=admin,
        )
        assert created.status_code == 201, created.text
        job = created.json()
        job_id = job["id"]
        stack.start("ai")
        await stack.wait_live("ai")

        # The contract is read as published: the id, the revision and the status arrive.
        async def synced() -> Any:
            rows = await stack.ai_rows("SELECT job_id, version, status, title FROM job_snapshot")
            return rows[0] if len(rows) == 1 else None

        row = await eventually(synced, "the job to be synced from job-service")
        assert (row["job_id"], row["version"], row["status"]) == (
            job_id,
            job["revision"],
            "Open",
        )
        assert row["title"] == "Backend Engineer"

        # A confirmed CV is scored against it.
        await _confirm_cv(stack, client)

        async def scored() -> list[dict[str, Any]] | None:
            matches = await _own_matches(stack, client)
            return matches if len(matches) == 1 else None

        [first] = await eventually(scored, "a score for the job")
        assert first["job"]["job_id"] == job_id and first["stale"] is False

        # The job is edited: a new revision, and the same candidate is scored again.
        edited = await client.patch(
            f"{stack.job_url}/admin/jobs/{job_id}",
            json={"required_skills": ["python"]},
            headers=admin,
        )
        assert edited.status_code == 200, edited.text
        revision = edited.json()["revision"]
        assert revision > job["revision"]

        async def rescored() -> dict[str, Any] | None:
            version = await stack.ai_value("SELECT job_version FROM match_result")
            matches = await _own_matches(stack, client)
            ok = version == revision and len(matches) == 1 and not matches[0]["stale"]
            return matches[0] if ok else None

        second = await eventually(rescored, "the edited job to be scored again")
        assert second["score"] > first["score"], "fewer requirements should not score lower"

        # The job is paused: it is no longer in the open list, and nothing tells us.
        paused = await client.post(
            f"{stack.job_url}/admin/jobs/{job_id}/status",
            json={"status": "Paused"},
            headers=admin,
        )
        assert paused.status_code == 200, paused.text

        async def no_longer_open() -> bool:
            status = await stack.ai_value("SELECT status FROM job_snapshot")
            return bool(status == "Paused")

        await eventually(no_longer_open, "the paused job to be noticed")
        # It leaves the candidate's list of open jobs, and its last score is still served,
        # labelled Stale (1.10).
        assert await _own_matches(stack, client) == []
        kept = await client.get(
            f"{stack.ai_url}/matches/me/jobs/{job_id}", headers=auth(CANDIDATE_TOKEN)
        )
        assert kept.status_code == 200 and kept.json()["stale"] is True, kept.text
