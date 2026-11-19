"""Local-stack harness for the threads end-to-end tests (threads Requirement 25).

Black box: no service code is imported. The fixture

- starts a minimal SMTP catcher (stdlib only) that plays the Local_Email_Sink's
  ``smtp`` target, so every email a service sends is inspectable here;
- migrates and starts identity-service, candidate-service and job-service as real
  ``uvicorn`` processes, each from its own directory and virtualenv, on free
  ports, against the local Docker Compose Postgres;
- talks to them only over HTTP.

The tests are marked ``e2e`` and skipped when ``DATABASE_URL`` is unset, when
Postgres is not reachable, or when ``uv`` is not installed. No AWS, no SQS.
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
from urllib.parse import urlsplit

import httpx
import pytest

SERVICES_DIR = Path(__file__).resolve().parents[3] / "services"
# Dedicated databases: the suite commits real data, so it never shares the
# databases the per-service test suites expect to start empty.
PG_DEFAULT = "postgresql+asyncpg://{svc}_svc:changeme@localhost:5432/{svc}_e2e"
INTERNAL_KEY = "local-dev-identity-internal-key"
SEED_ADMIN_PASSWORD = "e2e-seed-admin-password-1"
PASSWORD = "e2e-account-password-1"


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "e2e: end-to-end test against the local stack")


def _database_url(service: str) -> str:
    return os.getenv(f"E2E_{service.upper()}_DATABASE_URL", PG_DEFAULT.format(svc=service))


def _reachable(url: str) -> bool:
    parts = urlsplit(url.replace("+asyncpg", ""))
    try:
        with socket.create_connection((parts.hostname or "localhost", parts.port or 5432), 2):
            return True
    except OSError:
        return False


def _free_port() -> int:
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


@dataclass
class Stack:
    identity: httpx.Client
    candidate: httpx.Client
    job: httpx.Client
    smtp: SmtpCatcher
    frontend: str

    def login(self, address: str, password: str = PASSWORD) -> dict[str, str]:
        response = self.identity.post("/auth/login", json={"email": address, "password": password})
        response.raise_for_status()
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    def create_account(self, admin: dict[str, str], role: str) -> tuple[str, str]:
        address = f"e2e-{role.lower()}-{uuid.uuid4().hex[:10]}@example.com"
        response = self.identity.post(
            "/accounts",
            json={"email": address, "password": PASSWORD, "role": role},
            headers=admin,
        )
        response.raise_for_status()
        return response.json()["id"], address

    def contact(self, account_id: str) -> dict[str, str]:
        response = self.identity.get(
            f"/internal/accounts/{account_id}/contact", headers={"X-Internal-Api-Key": INTERNAL_KEY}
        )
        response.raise_for_status()
        return dict(response.json())

    def hl_recipients(self) -> list[dict[str, str]]:
        response = self.identity.get(
            "/internal/v1/hl-recipients", headers={"X-Internal-Api-Key": INTERNAL_KEY}
        )
        response.raise_for_status()
        return list(response.json()["recipients"])


def _run(cmd: list[str], cwd: Path, env: dict[str, str]) -> None:
    result = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd)} failed in {cwd.name}:\n{result.stderr[-2000:]}")


def _wait_live(url: str, process: subprocess.Popen[bytes], name: str) -> None:
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"{name} exited during startup")
        with contextlib.suppress(httpx.HTTPError):
            if httpx.get(f"{url}/health/live", timeout=2).status_code == 200:
                return
        time.sleep(0.5)
    raise RuntimeError(f"{name} did not become live")


@pytest.fixture(scope="session")
def stack() -> Iterator[Stack]:
    if not os.getenv("DATABASE_URL"):
        pytest.skip("DATABASE_URL not set; skipping end-to-end tests")
    if shutil.which("uv") is None:
        pytest.skip("uv is not installed; cannot start the local services")
    urls = {svc: _database_url(svc) for svc in ("identity", "candidate", "job")}
    if not all(_reachable(u) for u in urls.values()):
        pytest.skip("local Postgres is not reachable; run `docker compose up -d`")

    catcher = SmtpCatcher()
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _smtp_handler(catcher))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    smtp_port = server.server_address[1]

    ports = {svc: _free_port() for svc in urls}
    frontend = "http://frontend.e2e"
    base = {
        k: v
        for k, v in os.environ.items()
        if k in ("PATH", "HOME", "UV_CACHE_DIR", "LANG", "TMPDIR", "SYSTEMROOT")
    }
    common = {
        **base,
        "APP_ENV": "dev",
        "IDENTITY_SERVICE_BASE_URL": f"http://127.0.0.1:{ports['identity']}",
        "IDENTITY_INTERNAL_API_KEY": INTERNAL_KEY,
        "EMAIL_SENDER": "local",
        "EMAIL_LOCAL_SINK_MODE": "smtp",
        "EMAIL_LOCAL_SMTP_URL": f"smtp://127.0.0.1:{smtp_port}",
        "FRONTEND_BASE_URL": frontend,
        "THREAD_NOTIFICATION_WINDOW_MINUTES": "30",
    }
    envs = {
        "identity": {
            **common,
            "TOKEN_NOTIFIER": "logging",
            "SEED_ADMIN_EMAIL": "e2e-seed-admin@example.com",
            "SEED_ADMIN_PASSWORD": SEED_ADMIN_PASSWORD,
        },
        "candidate": {
            **common,
            "NOTIFIER": "email",
            "REMINDER_TRIGGER": "disabled",
            "AI_MATCHING_SERVICE_BASE_URL": "http://127.0.0.1:9",
        },
        "job": {
            **common,
            "THREAD_NOTIFIER": "email",
            "EXPIRY_SWEEP_TRIGGER": "disabled",
            "CANDIDATE_SERVICE_BASE_URL": f"http://127.0.0.1:{ports['candidate']}",
        },
    }
    processes: list[subprocess.Popen[bytes]] = []
    try:
        for svc, env in envs.items():
            env["DATABASE_URL"] = urls[svc]
            cwd = SERVICES_DIR / f"{svc}-service"
            _run(["uv", "run", "alembic", "upgrade", "head"], cwd, env)
            if svc == "identity":
                _run(["uv", "run", "python", "-m", "app.cli", "seed-admin"], cwd, env)
            process = subprocess.Popen(
                ["uv", "run", "uvicorn", "app.main:app", "--port", str(ports[svc])],
                cwd=cwd,
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            processes.append(process)
            _wait_live(f"http://127.0.0.1:{ports[svc]}", process, f"{svc}-service")
        clients = {
            svc: httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=20)
            for svc, port in ports.items()
        }
        yield Stack(
            identity=clients["identity"],
            candidate=clients["candidate"],
            job=clients["job"],
            smtp=catcher,
            frontend=frontend,
        )
        for client in clients.values():
            client.close()
    finally:
        for process in processes:
            process.terminate()
        for process in processes:
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(timeout=10)
        server.shutdown()


@pytest.fixture(scope="session")
def admin(stack: Stack) -> dict[str, str]:
    return stack.login("e2e-seed-admin@example.com", SEED_ADMIN_PASSWORD)
