"""Seed twice, check the Demo_Dataset, purge, check only demo data is gone (12.4-12.14).

Black box: the demo tool runs as its own process (``uv run python -m demo``) against
all five services started by ``harness.start_stack`` on free ports and dedicated
``*_e2e`` databases (see ../threads/README.md for creating them; this test also
needs ``application_e2e`` and ``ai_matching_e2e`` with the ``vector`` extension).
"""

import os
import subprocess
import uuid
from pathlib import Path

import pytest
from harness import (
    PASSWORD,
    SERVICE_DIRS,
    Stack,
    base_url,
    database_url,
    start_stack,
)

pytestmark = pytest.mark.e2e

DEMO_DIR = Path(__file__).resolve().parents[3] / "demo"
DEMO_PASSWORD = "e2e-demo-password-1"
SERVICES = ["identity", "candidate", "job", "application", "ai_matching"]


def _demo(stack: Stack, command: str) -> subprocess.CompletedProcess[str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if k in ("PATH", "HOME", "UV_CACHE_DIR", "LANG", "TMPDIR", "SYSTEMROOT")
    }
    env["DEMO_PASSWORD"] = DEMO_PASSWORD
    env["APP_ENV"] = "dev"
    env["DEMO_WAIT_SECONDS"] = "120"
    for svc in SERVICES:
        name = SERVICE_DIRS[svc]
        url_key = name.upper().replace("-", "_").replace("_SERVICE", "") + "_SERVICE_URL"
        env[url_key] = base_url(stack.ports[svc])
        env["DEMO_DATABASE_URL_" + name.upper().replace("-", "_")] = database_url(svc)
    return subprocess.run(
        ["uv", "run", "python", "-m", "demo", command],
        cwd=DEMO_DIR,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=600,
    )


@pytest.fixture(scope="module")
def stack() -> Stack:
    envs = {
        "identity": {
            "SEED_ADMIN_EMAIL": "demo.admin@example.org",
            "SEED_ADMIN_PASSWORD": DEMO_PASSWORD,
            "TOKEN_NOTIFIER": "logging",
        },
        "candidate": {"REMINDER_TRIGGER": "disabled"},
        "job": {"EXPIRY_SWEEP_TRIGGER": "disabled"},
        "ai_matching": {"MATCH_RECONCILE_INTERVAL_SECONDS": "5"},
    }
    with start_stack(SERVICES, envs, seed_admin=False, from_env_example=True) as running:
        yield running  # type: ignore[misc]


def _counts(stack: Stack, admin: dict[str, str]) -> dict[str, int]:
    page = stack.candidate.get("/admin/candidates", params={"limit": 100}, headers=admin).json()
    jobs = stack.job.get("/admin/jobs", headers=admin).json()
    return {"records": page["total"], "jobs": len(jobs["items"])}


def test_seed_twice_then_purge_only_demo_data(stack: Stack) -> None:
    first = _demo(stack, "seed")
    assert first.returncode == 0, first.stderr + first.stdout
    admin = stack.login("demo.admin@example.org", DEMO_PASSWORD)
    after_first = _counts(stack, admin)

    second = _demo(stack, "seed")
    assert second.returncode == 0, second.stderr + second.stdout
    assert "(0 change(s))" in second.stdout
    assert _counts(stack, admin) == after_first

    # The dataset (12.5, 12.6).
    states = {
        record["lifecycle_state"]
        for record in stack.candidate.get(
            "/admin/candidates", params={"limit": 100}, headers=admin
        ).json()["items"]
    }
    assert states >= {
        "Registered",
        "Under_Review",
        "One_on_One_Scheduled",
        "Approved_Active",
        "Declined",
    }
    active = stack.login("demo.candidate.5@example.org", DEMO_PASSWORD)
    statuses = {
        a["status"]
        for a in stack.application.get("/candidate/applications", headers=active).json()["items"]
    }
    assert {"Interested", "Submitted"} <= statuses
    assert stack.ai_matching.get("/matches/me", params={"lang": "en"}, headers=active).json()

    # Someone who is not part of the dataset.
    outsider_email = f"e2e-keep-{uuid.uuid4().hex[:8]}@example.com"
    created = stack.identity.post(
        "/accounts",
        json={"email": outsider_email, "password": PASSWORD, "role": "Candidate"},
        headers=admin,
    )
    assert created.status_code == 201, created.text

    purged = _demo(stack, "purge")
    assert purged.returncode == 0, purged.stderr + purged.stdout

    assert (
        stack.identity.post(
            "/auth/login", json={"email": "demo.admin@example.org", "password": DEMO_PASSWORD}
        ).status_code
        == 401
    )
    assert stack.login(outsider_email)  # untouched
    again = _demo(stack, "purge")
    assert again.returncode == 0, again.stderr
