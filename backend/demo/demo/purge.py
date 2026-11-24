"""``python -m demo purge``: remove the Demo_Dataset and nothing else (12.13).

No service has a public contract that deletes accounts, jobs, applications or
threads (gap G7), so each service removes its own rows with its own operator
command, ``python -m app.cli demo-purge`` (12.8). This tool only collects the
demo ids through public reads and runs those commands in dependency order,
stopping at the first failure; running it again is safe.
"""

import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from demo.client import Headers, Services, StepFailed, expect
from demo.config import SERVICES_DIR, DemoConfig, service_env
from demo.dataset import ADMIN_EMAIL, ALL_EMAILS, is_demo_email
from demo.seed import login

# Dependents first; identity last so the demo HL_Admin can sign in until then.
PURGE_ORDER = (
    "application-service",
    "job-service",
    "ai-matching-service",
    "candidate-service",
    "identity-service",
)


@dataclass
class DemoIds:
    accounts: set[str] = field(default_factory=set)
    records: set[str] = field(default_factory=set)
    jobs: set[str] = field(default_factory=set)
    cv_versions: set[str] = field(default_factory=set)


Runner = Callable[[Sequence[str], str], subprocess.CompletedProcess[str]]


def _run(cmd: Sequence[str], service: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(cmd),
        cwd=SERVICES_DIR / service,
        env=service_env(service),
        capture_output=True,
        text=True,
        check=False,
    )


def collect(services: Services, admin: Headers) -> DemoIds:
    ids = DemoIds()
    for email in ALL_EMAILS:
        found = expect(
            services.identity.get("/accounts", params={"email": email}, headers=admin),
            f"look up {email}",
        )
        ids.accounts.update(str(a["id"]) for a in found if is_demo_email(a["email"]))

    cursor: str | None = None
    while True:
        params: dict[str, str | int] = {"limit": 100}
        if cursor:
            params["cursor"] = cursor
        page = expect(
            services.candidate.get("/admin/candidates", params=params, headers=admin),
            "list candidate records",
        )
        for record in page["items"]:
            if record["account_identifier"] in ids.accounts:
                ids.records.add(str(record["id"]))
        cursor = page.get("next_cursor")
        if not cursor:
            break
    for record_id in ids.records:
        cv = services.candidate.get(f"/admin/candidates/{record_id}/cv", headers=admin)
        if cv.status_code == 200:
            ids.cv_versions.update(str(v["id"]) for v in cv.json().get("versions", []))

    job_cursor: str | None = None
    while True:
        job_params: dict[str, str | int] = {}
        if job_cursor:
            job_params["cursor"] = job_cursor
        jobs = expect(
            services.job.get("/admin/jobs", params=job_params, headers=admin), "list jobs"
        )
        for job in jobs["items"]:
            if str(job.get("posted_by")) in ids.accounts:
                ids.jobs.add(str(job["id"]))
        job_cursor = jobs.get("next_cursor")
        if not job_cursor:
            break
    return ids


def command(ids: DemoIds) -> list[str]:
    return [
        "uv",
        "run",
        "python",
        "-m",
        "app.cli",
        "demo-purge",
        "--account-ids",
        ",".join(sorted(ids.accounts)),
        "--record-ids",
        ",".join(sorted(ids.records)),
        "--job-ids",
        ",".join(sorted(ids.jobs)),
        "--cv-version-ids",
        ",".join(sorted(ids.cv_versions)),
    ]


def purge(services: Services, config: DemoConfig, run: Runner = _run) -> list[str]:
    admin = login(services, ADMIN_EMAIL, config.password)
    ids = collect(services, admin) if admin else DemoIds()
    lines: list[str] = []
    for service in PURGE_ORDER:
        result = run(command(ids), service)
        if result.returncode != 0:
            raise StepFailed(
                f"{service} demo-purge failed (exit {result.returncode}); nothing after it "
                f"ran. Fix the error and run purge again:\n{result.stderr[-800:]}"
            )
        lines.append(f"{service}: {result.stdout.strip()}")
    return lines
