"""Ingest from a local ``fixture`` Source, review, approve, then read the job as a
Candidate and on the public board; an unapproved, a rejected and an expired item stay
invisible (external-job-feed 23.2; Requirements 18.5, 19.1, 22.5, 26.1, 27.9).

Black box: all five services run through ``harness.start_stack`` on the dedicated
``*_e2e`` databases (see ../threads/README.md; ai_matching_e2e also needs
``CREATE EXTENSION vector``), the demo tool seeds the accounts as its own process,
runs are started with job-service's operator command ``run-external-job-ingestion``,
and everything else is HTTP. The ``fixture`` Provider reads a temporary directory and
ai-matching-service normalizes with its deterministic local model: no AWS account,
model credential or network. Each run uses its own token in titles and the Source
identifier, so the databases can be reused. Run from any service directory:
``DATABASE_URL=1 uv run pytest ../../tests/e2e/external_jobs -m e2e``.
"""

import json
import os
import subprocess
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from harness import SERVICE_DIRS, Stack, base_url, database_url, start_stack

pytestmark = pytest.mark.e2e

DEMO_DIR = Path(__file__).resolve().parents[3] / "demo"
DEMO_PASSWORD = "e2e-demo-password-1"
SERVICES = ["identity", "candidate", "job", "application", "ai_matching"]
ADMIN = "demo.admin@example.org"
# demo/dataset.py: Approved_Active, so job browsing is open to them.
CANDIDATE = "demo.candidate.7@example.org"
TOKEN = uuid.uuid4().hex[:8]
SOURCE = f"e2e-feed-{TOKEN}"
C = "/admin/external-jobs/companies"
Q = "/admin/external-jobs/review-queue"
# Values for any field the deterministic model could not ground (needs_value).
FILL: dict[str, Any] = {
    "title": "Feed role",
    "company_name": "Feed Co",
    "location": "Haifa",
    "is_remote": False,
    "employment_type": "Full_Time",
    "seniority": "Mid",
    "description": "A role read from the feed.",
    "application_link": "https://jobs.example.com/apply",
    "expiry_date": "2099-01-31",
}


def _record(key: str, title: str) -> dict[str, Any]:
    return {
        "id": key,
        "title": title,
        "location": "Haifa, Israel",
        "url": f"https://jobs.example.com/{SOURCE}/{key}",
        "apply_url": f"https://jobs.example.com/{SOURCE}/{key}/apply",
        "posted": "2026-11-20",
        "updated": None,
        "content": (
            f"{title}\nLocation: Haifa, Israel\nFull-time, Mid-level position.\n\n"
            "About the role\nYou will build and run APIs.\n\nRequirements\n"
            "- 3 years of Python experience\n- Experience with PostgreSQL\n\n"
            "Apply by 2099-01-31."
        ),
    }


TITLES = {key: f"Feed {key} {TOKEN}" for key in ("approved", "rejected", "pending", "expired")}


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


@pytest.fixture(scope="module")
def fixtures_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("feed-fixtures")


def _write(fixtures_dir: Path, keys: list[str]) -> None:
    payload = {"jobs": [_record(key, TITLES[key]) for key in keys]}
    (fixtures_dir / f"{SOURCE}.json").write_text(json.dumps(payload), encoding="utf-8")


@pytest.fixture(scope="module")
def stack(fixtures_dir: Path) -> Iterator[Stack]:
    envs = {
        "identity": {
            "SEED_ADMIN_EMAIL": ADMIN,
            "SEED_ADMIN_PASSWORD": DEMO_PASSWORD,
            "TOKEN_NOTIFIER": "logging",
        },
        "candidate": {"REMINDER_TRIGGER": "disabled"},
        "job": {
            "EXPIRY_SWEEP_TRIGGER": "disabled",
            "EXTERNAL_JOB_FIXTURES_DIR": str(fixtures_dir),
            "EXTERNAL_JOB_MIN_INTERVAL_HOURS": "0",  # allowed in APP_ENV=dev only
            "EXTERNAL_JOB_MISSING_THRESHOLD": "1",
            "JOB_NORMALIZATION_CLIENT_KIND": "http",
        },
    }
    with start_stack(SERVICES, envs, seed_admin=False, from_env_example=True) as running:
        _demo_seed(running)
        yield running


def _ingest(stack: Stack, source_id: str) -> str:
    return stack.run_cli("job", "run-external-job-ingestion", "--source-id", source_id)


def _queue(stack: Stack, admin: dict[str, str], source_id: str) -> dict[str, dict[str, Any]]:
    response = stack.job.get(Q, params={"source_id": source_id, "limit": 100}, headers=admin)
    assert response.status_code == 200, response.text
    return {item["title"]: item for item in response.json()["items"]}


def _visible(stack: Stack, candidate: dict[str, str]) -> str:
    seen = []
    board = stack.job.get("/public/jobs", params={"q": TOKEN})
    assert board.status_code == 200, board.text
    seen.append(board.text)
    browsing = stack.job.get("/candidate/jobs", params={"q": TOKEN}, headers=candidate)
    assert browsing.status_code == 200, browsing.text
    seen.append(browsing.text)
    return "\n".join(seen)


def test_ingest_review_approve_then_visible(stack: Stack, fixtures_dir: Path) -> None:
    admin = stack.login(ADMIN, DEMO_PASSWORD)
    candidate = stack.login(CANDIDATE, DEMO_PASSWORD)

    company = stack.job.post(C, json={"display_name": f"Feed Co {TOKEN}"}, headers=admin)
    assert company.status_code == 201, company.text
    company_id = company.json()["id"]
    source = stack.job.post(
        f"{C}/{company_id}/sources",
        json={"provider": "fixture", "source_identifier": SOURCE},
        headers=admin,
    )
    assert source.status_code == 201, source.text
    source_id = source.json()["id"]
    approval = stack.job.post(
        f"{C}/{company_id}/sources/{source_id}/approve",
        json={"note": "Local fixture for the end-to-end test"},
        headers=admin,
    )
    assert approval.status_code == 200, approval.text

    _write(fixtures_dir, list(TITLES))
    summary = _ingest(stack, source_id)
    assert "sources_read=1" in summary and "new=4" in summary, summary
    assert "pending_review=4" in summary, summary  # normalized by ai-matching-service
    queue = _queue(stack, admin, source_id)
    assert set(TITLES.values()) <= set(queue), (summary, list(queue))
    assert TOKEN not in _visible(stack, candidate)  # 18.5: nothing before approval

    item = queue[TITLES["approved"]]
    detail = stack.job.get(f"{Q}/{item['id']}", headers=admin).json()
    body = {name: FILL[name] for name in detail["needs_value"] if name in FILL}
    approved = stack.job.post(f"{Q}/{item['id']}/approve", json=body, headers=admin)
    assert approved.status_code == 200, approved.text
    job_id = approved.json()["linked_job_id"]
    rejected = stack.job.post(
        f"{Q}/{queue[TITLES['rejected']]['id']}/reject",
        json={"reason_code": "not_relevant"},
        headers=admin,
    )
    assert rejected.status_code == 200, rejected.text

    # The expired item disappears from the Source and expires on the next read.
    _write(fixtures_dir, ["approved", "rejected", "pending"])
    assert "expired=1" in _ingest(stack, source_id)
    queue = _queue(stack, admin, source_id)
    assert TITLES["pending"] in queue and TITLES["expired"] not in queue

    # The approved job is an ordinary Job: on the public board and in browsing (19.1).
    seen = _visible(stack, candidate)
    assert TITLES["approved"] in seen
    for key in ("rejected", "pending", "expired"):
        assert TITLES[key] not in seen, key
    read = stack.job.get(f"/candidate/jobs/{job_id}", headers=candidate)
    assert read.status_code == 200, read.text
    assert read.json()["title"] == TITLES["approved"]
    assert not any("external" in k or "source_content" in k for k in read.json())
    public = stack.job.get(f"/public/jobs/{job_id}")
    assert public.status_code == 200 and public.json()["title"] == TITLES["approved"]
