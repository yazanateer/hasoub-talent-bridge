"""A job posted after launch reaches the Candidate by email; its Stop_Link turns
alerts off, and the next run sends nothing (job-alerts 5.1; 1.1, 3.2, 4.2, 4.3).

Black box: all five services run through ``harness.start_stack`` on dedicated
``*_e2e`` databases (see ../threads/README.md for creating them; ai_matching_e2e
also needs ``CREATE EXTENSION vector``), the demo tool seeds the dataset as its
own process, the Alert_Run is started with ai-matching-service's operator command
``job-alerts-run``, and everything else is HTTP or the SMTP catcher.

Each run of the test uses its own far-future business dates, so the databases
can be reused: an earlier run's alert rows never block this one. Run from any
service directory: ``DATABASE_URL=1 uv run pytest ../../tests/e2e/job_alerts -m e2e``.
"""

import os
import random
import re
import subprocess
import time
import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from harness import SERVICE_DIRS, Stack, base_url, database_url, start_stack

pytestmark = pytest.mark.e2e

DEMO_DIR = Path(__file__).resolve().parents[3] / "demo"
DEMO_PASSWORD = "e2e-demo-password-1"
SERVICES = ["identity", "candidate", "job", "application", "ai_matching"]
ADMIN = "demo.admin@example.org"
# demo/dataset.py STRONG: Approved_Active, confirmed CV, a Recommended match with the
# HL job's skills.
CANDIDATE = "demo.candidate.7@example.org"
HL_SKILLS = (["Python", "FastAPI", "PostgreSQL"], ["Docker", "React"])
WAIT_SECONDS = 180.0
FRONTEND = "http://frontend.e2e"


def _far_zone() -> str:
    """A fixed-offset zone where it is about noon now, so 23:59 is hours away.

    The dispatcher then never finds the day due while the test runs; every run
    here comes from the operator command.
    """
    offset = 12 - datetime.now(UTC).hour
    if offset < -12:
        offset += 24
    if offset > 14:
        offset -= 24
    if offset == 0:
        return "Etc/GMT"
    # Etc/GMT-3 is UTC+3: the sign is inverted.
    return f"Etc/GMT{'-' if offset > 0 else '+'}{abs(offset)}"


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


def _until(what: str, check: Any) -> Any:
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        value = check()
        if value:
            return value
        if time.monotonic() > deadline:
            raise AssertionError(f"timed out waiting for {what}")
        time.sleep(2)


@pytest.fixture(scope="module")
def stack() -> Iterator[Stack]:
    envs = {
        "identity": {
            "SEED_ADMIN_EMAIL": ADMIN,
            "SEED_ADMIN_PASSWORD": DEMO_PASSWORD,
            "TOKEN_NOTIFIER": "logging",
        },
        "candidate": {"REMINDER_TRIGGER": "disabled"},
        "job": {"EXPIRY_SWEEP_TRIGGER": "disabled"},
        "ai_matching": {
            "MATCH_RECONCILE_INTERVAL_SECONDS": "5",
            "JOB_ALERTS_ENABLED": "true",
            "JOB_ALERT_LINK_SECRET": "e2e-job-alert-link-secret",
            "JOB_ALERT_RUN_TIME": "23:59",
            "BUSINESS_DAY_TIMEZONE": _far_zone(),
            # The email links point at the frontend, as the other services' do.
            "EMAIL_LINK_BASE_URL": FRONTEND,
        },
    }
    with start_stack(
        SERVICES, envs, seed_admin=False, from_env_example=True, frontend=FRONTEND
    ) as running:
        _demo_seed(running)
        yield running


def _post_job(stack: Stack, admin: dict[str, str], title: str) -> str:
    required, nice = HL_SKILLS
    response = stack.job.post(
        "/admin/jobs",
        json={
            "title": title,
            "company_name": "Example Cloud Ltd",
            "location": "Haifa",
            "is_remote": False,
            "employment_type": "Full_Time",
            "seniority": "Mid",
            "description": (
                "Build and run Python services with FastAPI and PostgreSQL. You will design "
                "REST APIs, own database schemas and improve CI."
            ),
            "required_skills": required,
            "nice_to_have_skills": nice,
            "application_link": "https://careers.example.org/jobs/alert-e2e",
            "expiry_date": (date.today() + timedelta(days=60)).isoformat(),
        },
        headers=admin,
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _recommended(stack: Stack, session: dict[str, str], job_id: str) -> None:
    def band() -> bool:
        one = stack.ai_matching.get(
            f"/matches/me/jobs/{job_id}", params={"lang": "en"}, headers=session
        )
        return one.status_code == 200 and one.json().get("band") == "Recommended"

    _until(f"a Recommended match on {job_id}", band)


def _run(stack: Stack, day: date) -> str:
    return stack.run_cli("ai_matching", "job-alerts-run", "--date", day.isoformat())


def test_new_job_alert_then_stop_link_then_nothing(stack: Stack) -> None:
    tag = uuid.uuid4().hex[:8]
    # Far-future business dates of this run only: earlier runs' rows never block it.
    first_day = date(2100, 1, 1) + timedelta(days=random.randrange(0, 20000) * 3)
    admin = stack.login(ADMIN, DEMO_PASSWORD)
    session = stack.login(CANDIDATE, DEMO_PASSWORD)
    account_id = stack.identity.get("/auth/me", headers=session).json()["id"]
    language = stack.contact(account_id)["preferred_locale"]

    # A reused database may hold an earlier run's "off": start from on (4.1).
    on = stack.ai_matching.put(
        "/candidate/job-alerts/setting", json={"enabled": True}, headers=session
    )
    assert on.status_code == 200 and on.json() == {"enabled": True}, on.text
    # Launch: the baseline (once per database), then a run that sends whatever the
    # seed left pending, so only jobs posted from here on are new.
    stack.run_cli(
        "ai_matching",
        "job-alerts-run",
        "--baseline",
        "--date",
        (first_day - timedelta(days=1)).isoformat(),
    )
    before = len(stack.smtp.to(CANDIDATE))

    # A job posted after launch that scores Recommended for the candidate (1.1).
    title = f"Backend Engineer (Python) - alert e2e {tag}"
    job_id = _post_job(stack, admin, title)
    _recommended(stack, session, job_id)

    output = _run(stack, first_day)
    assert "sent=" in output, output
    emails = stack.smtp.to(CANDIDATE)
    assert len(emails) == before + 1, output
    alert = emails[-1]
    # In the candidate's language (3.2), naming the job with its link (3.1).
    assert alert.locale == language
    assert title in alert.body
    assert f"{stack.frontend}/candidate/jobs/{job_id}" in alert.body

    # The Stop_Link turns alerts off without a sign-in (4.2).
    [token] = re.findall(rf"{re.escape(stack.frontend)}/job-alerts/stop\?token=(\S+)", alert.body)
    stopped = stack.ai_matching.post("/job-alerts/stop", json={"token": token})
    assert stopped.status_code == 200 and stopped.json() == {"result": "stopped"}, stopped.text
    setting = stack.ai_matching.get("/candidate/job-alerts/setting", headers=session)
    assert setting.json() == {"enabled": False}

    # The next run sends nothing, even with a new Recommended job (4.3).
    second = _post_job(stack, admin, f"{title} (second)")
    _recommended(stack, session, second)
    _run(stack, first_day + timedelta(days=1))
    assert len(stack.smtp.to(CANDIDATE)) == before + 1
