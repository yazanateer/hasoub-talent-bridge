"""Re-copy the response schemas the Assistant's sources read (ai-help-assistant 2.5).

Run from backend/services/ai-matching-service when another service changes one of
these endpoints:

    uv run python tests/contracts/refresh_assistant_contracts.py

For each service it starts a separate Python in that service's own project
(``uv run --project``), asks FastAPI for its published OpenAPI document, and keeps
only the 200 response of each endpoint listed below with the components it
references. Services never import each other; this JSON copy is how a breaking
change shows up here (see tests/contracts/README.md).
"""

import json
import subprocess
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SERVICES = HERE.parents[2]

ENDPOINTS: dict[str, list[str]] = {
    "candidate-service": [
        "/candidates/me",
        "/candidates/me/cv",
        "/candidates/me/scheduling-request",
        "/candidates/me/threads",
        "/admin/candidates",
        "/admin/review-queue",
        "/admin/meetings",
        "/admin/meetings/pending-outcome",
        "/admin/candidates/{record_id}/file",
    ],
    "job-service": ["/candidate/jobs", "/referrer/jobs", "/referrer/threads", "/admin/jobs"],
    "application-service": ["/candidate/applications", "/admin/applications"],
    "identity-service": ["/referrers/me/profile", "/admin/referrers/queue"],
}

# Only what each app needs to build its OpenAPI document; nothing is connected.
EXPORT_ENV = {
    "DATABASE_URL": "postgresql+asyncpg://contract:contract@localhost:5432/contract",
    "FRONTEND_BASE_URL": "http://localhost:5173",
}

_DUMP = "import json; from app.main import create_app; print(json.dumps(create_app().openapi()))"


def _openapi(service: str) -> dict[str, Any]:
    import os

    result = subprocess.run(
        ["uv", "run", "--project", str(SERVICES / service), "python", "-c", _DUMP],
        cwd=SERVICES / service,
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, **EXPORT_ENV},
    )
    document: dict[str, Any] = json.loads(result.stdout.strip().splitlines()[-1])
    return document


def _refs(node: Any, found: set[str]) -> None:
    if isinstance(node, dict):
        ref = node.get("$ref")
        if isinstance(ref, str):
            found.add(ref.rsplit("/", 1)[-1])
        for value in node.values():
            _refs(value, found)
    elif isinstance(node, list):
        for value in node:
            _refs(value, found)


def extract(document: dict[str, Any], paths: list[str]) -> dict[str, Any]:
    components = document.get("components", {}).get("schemas", {})
    responses: dict[str, Any] = {}
    for path in paths:
        operation = document["paths"][path]["get"]
        responses[path] = operation["responses"]["200"]["content"]["application/json"]["schema"]
    needed: set[str] = set()
    _refs(responses, needed)
    done: set[str] = set()
    while needed - done:
        name = (needed - done).pop()
        done.add(name)
        _refs(components[name], needed)
    return {"responses": responses, "components": {name: components[name] for name in sorted(done)}}


def main() -> None:
    for service, paths in ENDPOINTS.items():
        snapshot = extract(_openapi(service), paths)
        target = HERE / f"assistant_{service.replace('-', '_')}_v1.json"
        target.write_text(json.dumps(snapshot, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"wrote {target.name}: {len(paths)} endpoints, {len(snapshot['components'])} schemas")


if __name__ == "__main__":
    main()
