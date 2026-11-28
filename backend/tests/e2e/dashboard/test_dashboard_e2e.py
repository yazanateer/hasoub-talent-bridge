"""The Admin_Workspace across services (admin-dashboard-and-analytics 2.1, 2.2, 2.8,
7.5, 7.6, task 5.1).

All five services run through ``harness.start_stack`` on dedicated ``*_e2e``
databases with the ``http`` count and activity sources on, and the demo tool seeds
the dataset as its own process. Time cannot pass in a test, so the few rows whose
age matters are aged with plain SQL on the owning service's own e2e database; every
read and every status change goes through the services' HTTP APIs. Run from any
service directory: ``DATABASE_URL=1 uv run pytest ../../tests/e2e/dashboard -m e2e``.
"""

import asyncio
import os
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from harness import SERVICE_DIRS, Stack, base_url, database_url, start_stack
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

pytestmark = pytest.mark.e2e

DEMO_DIR = Path(__file__).resolve().parents[3] / "demo"
DEMO_PASSWORD = "e2e-demo-password-1"
SERVICES = ["identity", "candidate", "job", "application", "ai_matching"]
ACTIVE = "demo.candidate.5@example.org"  # Approved_Active, with a Submitted application


def _demo_seed(stack: Stack) -> None:
    env = {
        k: v
        for k, v in os.environ.items()
        if k in ("PATH", "HOME", "UV_CACHE_DIR", "LANG", "TMPDIR", "SYSTEMROOT")
    }
    env.update({"DEMO_PASSWORD": DEMO_PASSWORD, "APP_ENV": "dev", "DEMO_WAIT_SECONDS": "120"})
    for svc in SERVICES:
        name = SERVICE_DIRS[svc]
        env[name.upper().replace("-", "_").replace("_SERVICE", "") + "_SERVICE_URL"] = base_url(
            stack.ports[svc]
        )
        env["DEMO_DATABASE_URL_" + name.upper().replace("-", "_")] = database_url(svc)
    result = subprocess.run(
        ["uv", "run", "python", "-m", "demo", "seed"],
        cwd=DEMO_DIR,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=600,
    )
    assert result.returncode == 0, result.stderr + result.stdout


def _sql(service: str, statement: str, **params: Any) -> None:
    async def run() -> None:
        engine = create_async_engine(database_url(service))
        async with engine.begin() as connection:
            await connection.execute(text(statement), params)
        await engine.dispose()

    asyncio.run(run())


@pytest.fixture(scope="module")
def stack() -> Iterator[Stack]:
    envs = {
        "identity": {
            "SEED_ADMIN_EMAIL": "demo.admin@example.org",
            "SEED_ADMIN_PASSWORD": DEMO_PASSWORD,
            "TOKEN_NOTIFIER": "logging",
        },
        "candidate": {
            "REMINDER_TRIGGER": "disabled",
            "CANDIDATE_ACTIVITY_SOURCE_KIND": "http",
            "DASHBOARD_CANDIDATE_INACTIVE_DAYS": "3",
        },
        "job": {
            "EXPIRY_SWEEP_TRIGGER": "disabled",
            "JOB_APPLICATION_COUNT_SOURCE_KIND": "http",
        },
        "ai_matching": {"MATCH_RECONCILE_INTERVAL_SECONDS": "5"},
    }
    with start_stack(SERVICES, envs, seed_admin=False, from_env_example=True) as running:
        _demo_seed(running)
        yield running


def test_dashboard_across_services(stack: Stack) -> None:
    admin = stack.login("demo.admin@example.org", DEMO_PASSWORD)
    candidate = stack.login(ACTIVE, DEMO_PASSWORD)
    me = stack.identity.get("/auth/me", headers=candidate).json()["id"]
    record = stack.candidate.get("/candidates/me", headers=candidate).json()
    submitted = next(
        a
        for a in stack.application.get("/candidate/applications", headers=candidate).json()["items"]
        if a["status"] == "Submitted"
    )

    # 2.1: an application left in Submitted past the threshold is listed.
    _sql(
        "application",
        "UPDATE application SET status_changed_at = now() - interval '20 days' WHERE id = :id",
        id=submitted["id"],
    )
    stalled = stack.application.get("/admin/dashboard/attention/applications", headers=admin)
    assert stalled.status_code == 200, stalled.text
    item = next(i for i in stalled.json() if i["application_id"] == submitted["id"])
    assert item["days"] == 20 and item["status"] == "Submitted"
    assert item["job_title"] and item["candidate_name"]

    # 2.2: with every activity aged, the Approved_Active candidate is inactive ...
    _sql(
        "candidate",
        "UPDATE candidate_timeline_entry SET created_at = now() - interval '10 days' "
        "WHERE record_id = :id",
        id=record["id"],
    )
    _sql(
        "application",
        "UPDATE application_timeline_entry SET created_at = now() - interval '10 days' "
        "WHERE application_id IN "
        "(SELECT id FROM application WHERE candidate_account_id = :account)",
        account=me,
    )
    inactive = stack.candidate.get("/admin/dashboard/attention/candidates", headers=admin)
    assert inactive.status_code == 200, inactive.text
    assert record["id"] in {i["record_id"] for i in inactive.json()}

    # ... and leaves the list once they change an application status themselves (2.8).
    changed = stack.application.post(
        f"/candidate/applications/{submitted['id']}/status",
        json={"status": "Interviewing"},
        headers=candidate,
    )
    assert changed.status_code == 200, changed.text
    again = stack.candidate.get("/admin/dashboard/attention/candidates", headers=admin).json()
    assert record["id"] not in {i["record_id"] for i in again}
    after = stack.application.get("/admin/dashboard/attention/applications", headers=admin)
    assert submitted["id"] not in {i["application_id"] for i in after.json()}

    # The Jobs view has counts while application-service answers (7.5).
    overview = stack.job.get("/admin/dashboard/jobs", headers=admin).json()
    assert overview["counts_available"] is True

    # 7.6: stopping application-service makes only the dependent parts unavailable.
    process = stack.processes["application"]
    process.terminate()
    process.wait(timeout=10)
    down = stack.candidate.get("/admin/dashboard/attention/candidates", headers=admin)
    assert down.status_code == 503
    assert down.json()["error"]["code"] == "activity_unavailable"
    assert (
        stack.candidate.get("/admin/dashboard/queue/registered", headers=admin).status_code == 200
    )
    assert stack.candidate.get("/admin/dashboard/today", headers=admin).status_code == 200
    pipeline = stack.candidate.get("/admin/dashboard/pipeline", headers=admin)
    assert pipeline.status_code == 200
    assert all(i["activity_partial"] for i in pipeline.json()["items"])
    jobs = stack.job.get("/admin/dashboard/jobs", headers=admin).json()
    assert jobs["counts_available"] is False and jobs["rows"]
    expiring = stack.job.get(
        "/admin/dashboard/attention/jobs",
        params={"rule": "job_expiring"},
        headers=admin,
    )
    assert expiring.status_code == 200
    assert (
        stack.job.get(
            "/admin/dashboard/attention/jobs",
            params={"rule": "job_no_interest"},
            headers=admin,
        ).status_code
        == 503
    )
