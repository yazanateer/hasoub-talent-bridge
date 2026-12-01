"""Shared local-stack harness for end-to-end tests (threads 25, ui-integration 12.10).

Black box: no service code is imported. ``start_stack``

- starts a minimal SMTP catcher (stdlib only) that plays the Local_Email_Sink's
  ``smtp`` target, so every email a service sends is inspectable here;
- migrates and starts the requested services (any of the five) as real
  ``uvicorn`` processes, each from its own directory and virtualenv, on free
  ports, against the local Docker Compose Postgres;
- returns a ``Stack`` that talks to them only over HTTP.

Callers skip when ``DATABASE_URL`` is unset, Postgres is not reachable or ``uv``
is not installed (``require_local_stack``). No AWS, no SQS.

``remote_stack`` is the same ``Stack`` for a deployed Environment (infra-baseline 5.1):
with ``CLOUD_BASE_URL`` set it starts nothing and sends every public call through the
Public_Origin, at ``/api/<prefix>/...`` as the SPA does. Internal routes are not
reachable there by design, so ``contact``, ``hl_recipients`` and ``run_cli`` do not work
on it.
"""

import contextlib
import email
import os
import shutil
import socket
import socketserver
import subprocess
import threading
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from email.message import Message
from pathlib import Path
from typing import IO
from urllib.parse import urlsplit

import httpx
import pytest

SERVICES_DIR = Path(__file__).resolve().parents[2] / "services"
# Dedicated databases: the suite commits real data, so it never shares the
# databases the per-service test suites expect to start empty.
PG_DEFAULT = "postgresql+asyncpg://{svc}_svc:changeme@localhost:5432/{svc}_e2e"
INTERNAL_KEY = "local-dev-identity-internal-key"
SEED_ADMIN_PASSWORD = "e2e-seed-admin-password-1"
PASSWORD = "e2e-account-password-1"


def database_url(service: str) -> str:
    return os.getenv(f"E2E_{service.upper()}_DATABASE_URL", PG_DEFAULT.format(svc=service))


def reachable(url: str) -> bool:
    parts = urlsplit(url.replace("+asyncpg", ""))
    try:
        with socket.create_connection((parts.hostname or "localhost", parts.port or 5432), 2):
            return True
    except OSError:
        return False


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


# A minimal SMTP catcher: enough of RFC 5321 for smtplib's send_message.


@dataclass
class CaughtEmail:
    recipients: list[str]
    message: Message

    @property
    def body(self) -> str:
        payload = self.message.get_payload(decode=True)
        if isinstance(payload, bytes):
            return payload.decode(self.message.get_content_charset() or "utf-8")
        return str(self.message.get_payload())

    @property
    def locale(self) -> str:
        return str(self.message.get("Content-Language", ""))


@dataclass
class SmtpCatcher:
    emails: list[CaughtEmail] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def to(self, address: str) -> list[CaughtEmail]:
        with self.lock:
            return [e for e in self.emails if address in e.recipients]


def _smtp_handler(catcher: SmtpCatcher) -> type[socketserver.StreamRequestHandler]:
    class Handler(socketserver.StreamRequestHandler):
        def reply(self, line: str) -> None:
            self.wfile.write(f"{line}\r\n".encode())

        def handle(self) -> None:
            self.reply("220 e2e-catcher ESMTP")
            recipients: list[str] = []
            while True:
                raw = self.rfile.readline()
                if not raw:
                    return
                command = raw.decode(errors="replace").strip()
                verb = command.split(" ", 1)[0].upper()
                if verb in ("EHLO", "HELO"):
                    self.reply("250-e2e-catcher")
                    self.reply("250 8BITMIME")
                elif verb == "MAIL":
                    recipients = []
                    self.reply("250 OK")
                elif verb == "RCPT":
                    recipients.append(command.split(":", 1)[1].strip().strip("<>"))
                    self.reply("250 OK")
                elif verb == "DATA":
                    self.reply("354 End data with <CR><LF>.<CR><LF>")
                    lines: list[bytes] = []
                    while (line := self.rfile.readline()) not in (b".\r\n", b""):
                        lines.append(line[1:] if line.startswith(b"..") else line)
                    parsed = email.message_from_bytes(b"".join(lines))
                    with catcher.lock:
                        catcher.emails.append(CaughtEmail(list(recipients), parsed))
                    self.reply("250 OK")
                elif verb == "QUIT":
                    self.reply("221 Bye")
                    return
                else:
                    self.reply("250 OK")

    return Handler


# The stack.

SERVICE_DIRS = {
    "identity": "identity-service",
    "candidate": "candidate-service",
    "job": "job-service",
    "application": "application-service",
    "ai_matching": "ai-matching-service",
}


# What the SPA puts in front of each service's public routes (frontend/vite.config.ts); the
# Public_Origin's edge removes the prefix before the request reaches the service.
PUBLIC_PREFIXES = {
    "identity": "/api/identity",
    "candidate": "/api/candidates",
    "job": "/api/jobs",
    "application": "/api/applications",
    "ai_matching": "/api/ai",
}


@dataclass
class Stack:
    clients: dict[str, httpx.Client]
    ports: dict[str, int]
    smtp: SmtpCatcher
    frontend: str
    # Each service's uvicorn process, so a test can stop one (admin-dashboard 5.1).
    processes: dict[str, "subprocess.Popen[bytes]"] = field(default_factory=dict)
    # The environment each service runs with, so a test can run that service's
    # operator command with the same settings (job-alerts 5.1).
    envs: dict[str, dict[str, str]] = field(default_factory=dict)
    # True for a deployed Environment reached through its Public_Origin.
    remote: bool = False

    def __getattr__(self, name: str) -> httpx.Client:
        clients = self.__dict__.get("clients", {})
        if name in clients:
            return clients[name]
        raise AttributeError(name)

    def login(self, address: str, password: str = PASSWORD) -> dict[str, str]:
        response = self.clients["identity"].post(
            "/auth/login", json={"email": address, "password": password}
        )
        response.raise_for_status()
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    def create_account(self, admin: dict[str, str], role: str) -> tuple[str, str]:
        address = f"e2e-{role.lower()}-{uuid.uuid4().hex[:10]}@example.com"
        response = self.clients["identity"].post(
            "/accounts",
            json={"email": address, "password": PASSWORD, "role": role},
            headers=admin,
        )
        response.raise_for_status()
        return response.json()["id"], address

    def contact(self, account_id: str) -> dict[str, str]:
        response = self.clients["identity"].get(
            f"/internal/accounts/{account_id}/contact", headers={"X-Internal-Api-Key": INTERNAL_KEY}
        )
        response.raise_for_status()
        return dict(response.json())

    def run_cli(self, service: str, *args: str) -> str:
        """Run ``python -m app.cli <args>`` in ``service`` with its own settings; its stdout."""
        result = subprocess.run(
            ["uv", "run", "python", "-m", "app.cli", *args],
            cwd=SERVICES_DIR / SERVICE_DIRS[service],
            env=self.envs[service],
            capture_output=True,
            text=True,
            check=False,
            timeout=300,
        )
        if result.returncode != 0:
            raise RuntimeError(f"app.cli {' '.join(args)} failed:\n{result.stderr[-2000:]}")
        return result.stdout

    def hl_recipients(self) -> list[dict[str, str]]:
        response = self.clients["identity"].get(
            "/internal/v1/hl-recipients", headers={"X-Internal-Api-Key": INTERNAL_KEY}
        )
        response.raise_for_status()
        return list(response.json()["recipients"])


def run(cmd: list[str], cwd: Path, env: dict[str, str]) -> None:
    result = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd)} failed in {cwd.name}:\n{result.stderr[-2000:]}")


def wait_live(url: str, process: subprocess.Popen[bytes], name: str) -> None:
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"{name} exited during startup")
        with contextlib.suppress(httpx.HTTPError):
            if httpx.get(f"{url}/health/live", timeout=2).status_code == 200:
                return
        time.sleep(0.5)
    raise RuntimeError(f"{name} did not become live")


def require_local_stack(services: list[str]) -> dict[str, str]:
    """Database URLs of ``services``; skips the caller when the stack cannot run."""
    if not os.getenv("DATABASE_URL"):
        pytest.skip("DATABASE_URL not set; skipping end-to-end tests")
    if shutil.which("uv") is None:
        pytest.skip("uv is not installed; cannot start the local services")
    urls = {svc: database_url(svc) for svc in services}
    if not all(reachable(u) for u in urls.values()):
        pytest.skip("local Postgres is not reachable; run `docker compose up -d`")
    return urls


def env_example(service_dir: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in (service_dir / ".env.example").read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    return values


def base_url(port: int) -> str:
    return f"http://127.0.0.1:{port}"


@contextlib.contextmanager
def start_stack(
    services: list[str],
    envs: dict[str, dict[str, str]],
    *,
    seed_admin: bool = True,
    frontend: str = "http://frontend.e2e",
    from_env_example: bool = False,
) -> Iterator[Stack]:
    """Migrate and start ``services``; ``envs`` holds each one's extra settings.

    Common settings (APP_ENV, peer base URLs, the SMTP sink, the frontend URL)
    are filled in; a value in ``envs`` wins. identity-service's own
    ``seed-admin`` command runs when ``seed_admin`` is true. With
    ``from_env_example`` every key of the service's ``.env.example`` is passed
    too, so a developer's own ``.env`` cannot change the result.
    """
    urls = require_local_stack(services)
    catcher = SmtpCatcher()
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _smtp_handler(catcher))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    smtp_port = server.server_address[1]

    ports = {svc: free_port() for svc in services}
    inherited = {
        k: v
        for k, v in os.environ.items()
        if k in ("PATH", "HOME", "UV_CACHE_DIR", "LANG", "TMPDIR", "SYSTEMROOT")
    }
    peers = {f"{svc.upper()}_SERVICE_BASE_URL": base_url(port) for svc, port in ports.items()}
    common = {
        **inherited,
        **peers,
        "APP_ENV": "dev",
        "IDENTITY_INTERNAL_API_KEY": INTERNAL_KEY,
        "EMAIL_SENDER": "local",
        "EMAIL_LOCAL_SINK_MODE": "smtp",
        "EMAIL_LOCAL_SMTP_URL": f"smtp://127.0.0.1:{smtp_port}",
        "FRONTEND_BASE_URL": frontend,
    }
    # E2E_LOG_DIR keeps each service's output in <dir>/<service>.log, to read when a check fails.
    log_dir = os.getenv("E2E_LOG_DIR")
    log_files: dict[str, IO[bytes]] = {}
    processes: list[subprocess.Popen[bytes]] = []
    by_service: dict[str, subprocess.Popen[bytes]] = {}
    service_envs: dict[str, dict[str, str]] = {}
    clients: dict[str, httpx.Client] = {}
    try:
        for svc in services:
            cwd = SERVICES_DIR / SERVICE_DIRS[svc]
            output: int | IO[bytes] = subprocess.DEVNULL
            if log_dir:
                output = log_files.setdefault(svc, (Path(log_dir) / f"{svc}.log").open("wb"))
            documented = env_example(cwd) if from_env_example else {}
            env = {**documented, **common, **envs.get(svc, {}), "DATABASE_URL": urls[svc]}
            service_envs[svc] = env
            run(["uv", "run", "alembic", "upgrade", "head"], cwd, env)
            if svc == "identity" and seed_admin:
                run(["uv", "run", "python", "-m", "app.cli", "seed-admin"], cwd, env)
            process = subprocess.Popen(
                ["uv", "run", "uvicorn", "app.main:app", "--port", str(ports[svc])],
                cwd=cwd,
                env=env,
                stdout=output,
                stderr=subprocess.STDOUT if log_dir else subprocess.DEVNULL,
            )
            processes.append(process)
            by_service[svc] = process
            wait_live(base_url(ports[svc]), process, SERVICE_DIRS[svc])
        clients = {
            svc: httpx.Client(base_url=base_url(port), timeout=20) for svc, port in ports.items()
        }
        yield Stack(
            clients=clients,
            ports=ports,
            smtp=catcher,
            frontend=frontend,
            processes=by_service,
            envs=service_envs,
        )
    finally:
        for client in clients.values():
            client.close()
        for process in processes:
            process.terminate()
        for process in processes:
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(timeout=10)
        for log_file in log_files.values():
            log_file.close()
        server.shutdown()


def cloud_base_url() -> str | None:
    """The Public_Origin of the Environment to check, or None (infra-baseline 5.1)."""
    value = os.getenv("CLOUD_BASE_URL", "").strip().rstrip("/")
    return value or None


@contextlib.contextmanager
def remote_stack(origin: str, *, services: list[str] | None = None) -> Iterator[Stack]:
    """A ``Stack`` for the Environment at ``origin``: nothing is started or migrated.

    Every client's base URL is ``<origin>/api/<prefix>``, so a path means the same as in
    the local stack. Redirects are not followed: a check that expects one reads it.
    """
    if not origin.startswith("https://"):
        raise ValueError(f"The Public_Origin must be https, not {origin!r}")
    wanted = services or list(PUBLIC_PREFIXES)
    clients = {
        svc: httpx.Client(base_url=f"{origin}{PUBLIC_PREFIXES[svc]}", timeout=30) for svc in wanted
    }
    try:
        yield Stack(
            clients=clients,
            ports={},
            smtp=SmtpCatcher(),
            frontend=origin,
            remote=True,
        )
    finally:
        for client in clients.values():
            client.close()
