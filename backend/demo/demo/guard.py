"""Refuse to run against anything but local development services (12.10, Property 9).

No service exposes its APP_ENV over HTTP (gap G8), so the guard reads it from
the process environment, else from each service's own ``.env``, else the
service default (``dev``). Every service URL must point at a loopback host.
Nothing is requested before the guard passes.
"""

import ipaddress
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from demo.config import SERVICES, SERVICES_DIR, read_env_file

REQUIRED_APP_ENV = "dev"
LOOPBACK_NAMES = {"localhost"}


@dataclass(frozen=True)
class GuardFailure:
    service: str
    message: str


def service_app_env(
    service: str, environ: Mapping[str, str], services_dir: Path = SERVICES_DIR
) -> str:
    if "APP_ENV" in environ:
        return environ["APP_ENV"]
    file_values = read_env_file(services_dir / service / ".env")
    return file_values.get("APP_ENV", REQUIRED_APP_ENV)


def is_loopback(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    if host in LOOPBACK_NAMES:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check(
    urls: Mapping[str, str],
    environ: Mapping[str, str],
    services_dir: Path = SERVICES_DIR,
    password: str | None = None,
) -> list[GuardFailure]:
    failures: list[GuardFailure] = []
    for service in SERVICES:
        app_env = service_app_env(service, environ, services_dir)
        if app_env != REQUIRED_APP_ENV:
            failures.append(
                GuardFailure(
                    service,
                    f"{service}: APP_ENV is {app_env!r}; the demo requires "
                    f"APP_ENV={REQUIRED_APP_ENV}.",
                )
            )
        url = urls.get(service, "")
        if not is_loopback(url):
            failures.append(
                GuardFailure(
                    service,
                    f"{service}: {url!r} is not a loopback address; the demo only runs "
                    "against services on this machine.",
                )
            )
    if password is not None and len(password) < 12:
        failures.append(
            GuardFailure(
                "demo",
                "DEMO_PASSWORD must be set (at least 12 characters); copy backend/demo/"
                ".env.example to backend/demo/.env.",
            )
        )
    return failures
