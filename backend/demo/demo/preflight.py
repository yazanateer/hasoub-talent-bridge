"""Before any write: every service is live, ready and migrated (12.9)."""

import uuid
from dataclasses import dataclass

import httpx

from demo.client import Headers, Services
from demo.config import SERVICES


@dataclass(frozen=True)
class PreflightFailure:
    service: str
    message: str


def _not_reachable(service: str) -> PreflightFailure:
    return PreflightFailure(
        service,
        f"{service} is not reachable: start it (`uv run uvicorn app.main:app --port "
        f"<port>` in backend/services/{service}), see README 'Run the full local demo'.",
    )


def _not_migrated(service: str) -> PreflightFailure:
    return PreflightFailure(
        service,
        f"{service} is not migrated: run `uv run alembic upgrade head` in "
        f"backend/services/{service}.",
    )


def check_health(services: Services) -> list[PreflightFailure]:
    failures: list[PreflightFailure] = []
    for service in SERVICES:
        client = services.clients[service]
        try:
            ready = client.get("/health/ready", timeout=5)
        except httpx.HTTPError:
            failures.append(_not_reachable(service))
            continue
        if ready.status_code != 200:
            failures.append(
                PreflightFailure(
                    service,
                    f"{service} is running but not ready ({ready.status_code}): check its "
                    "database connection and logs.",
                )
            )
    return failures


def check_migrated(services: Services, admin: Headers) -> list[PreflightFailure]:
    """One authenticated read per service that needs its tables; 5xx means not migrated."""
    probes = {
        "candidate-service": (services.candidate, "/admin/review-queue"),
        "job-service": (services.job, "/admin/jobs"),
        "application-service": (services.application, "/admin/applications"),
        "ai-matching-service": (services.ai, f"/admin/jobs/{uuid.uuid4()}/ranking"),
    }
    failures: list[PreflightFailure] = []
    for service, (client, path) in probes.items():
        try:
            response = client.get(path, headers=admin)
        except httpx.HTTPError:
            failures.append(_not_reachable(service))
            continue
        if response.status_code >= 500:
            failures.append(_not_migrated(service))
    return failures
