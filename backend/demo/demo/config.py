"""Demo tool settings from the process environment, then ``backend/demo/.env``."""

import os
from dataclasses import dataclass
from pathlib import Path

DEMO_DIR = Path(__file__).resolve().parents[1]
SERVICES_DIR = DEMO_DIR.parent / "services"

SERVICES = (
    "identity-service",
    "candidate-service",
    "job-service",
    "application-service",
    "ai-matching-service",
)
URL_KEYS = {
    "identity-service": "IDENTITY_SERVICE_URL",
    "candidate-service": "CANDIDATE_SERVICE_URL",
    "job-service": "JOB_SERVICE_URL",
    "application-service": "APPLICATION_SERVICE_URL",
    "ai-matching-service": "AI_MATCHING_SERVICE_URL",
}
DEFAULT_URLS = {
    "identity-service": "http://127.0.0.1:8001",
    "candidate-service": "http://127.0.0.1:8002",
    "job-service": "http://127.0.0.1:8003",
    "application-service": "http://127.0.0.1:8004",
    "ai-matching-service": "http://127.0.0.1:8005",
}


def read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip('"').strip("'")
    return values


@dataclass(frozen=True)
class DemoConfig:
    password: str
    urls: dict[str, str]
    wait_seconds: float


def load_config(environ: dict[str, str] | None = None) -> DemoConfig:
    env = {**read_env_file(DEMO_DIR / ".env"), **(environ if environ is not None else os.environ)}
    password = env.get("DEMO_PASSWORD", "")
    urls = {svc: env.get(URL_KEYS[svc], DEFAULT_URLS[svc]).rstrip("/") for svc in SERVICES}
    return DemoConfig(
        password=password,
        urls=urls,
        wait_seconds=float(env.get("DEMO_WAIT_SECONDS", "60")),
    )


def service_env(service: str, environ: dict[str, str] | None = None) -> dict[str, str]:
    """Environment for a service's own command run by this tool.

    The service reads its ``.env`` as usual. For an isolated test stack,
    ``DEMO_DATABASE_URL_<SERVICE>`` (for example
    ``DEMO_DATABASE_URL_IDENTITY_SERVICE``) replaces its DATABASE_URL.
    """
    env = dict(os.environ if environ is None else environ)
    env.pop("DATABASE_URL", None)
    override = env.get("DEMO_DATABASE_URL_" + service.upper().replace("-", "_"))
    if override:
        env["DATABASE_URL"] = override
    return env
