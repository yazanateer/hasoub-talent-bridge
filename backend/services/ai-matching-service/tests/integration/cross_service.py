"""A real candidate-service and a real ai-matching-service, talking over HTTP.

Used by ``test_cross_service_flow.py`` (matching-and-scoring task 19). Nothing is
overridden: each service runs as its own ``uvicorn`` process from its own virtual
environment, on its own throwaway database (created here, dropped afterwards),
with the local providers the spec names (``JOB_SOURCE_KIND=fixture``,
``NOTES_SOURCE_KIND=none``, ``EMBEDDING_CLIENT_KIND=local``,
``MODEL_CLIENT_KIND=stub``) and no address outside 127.0.0.1. Only identity-service
is replaced, by a small fake that answers ``GET /auth/me`` for known tokens.

The databases need a superuser to create, so the whole module is opt-in:
``CROSS_SERVICE_ADMIN_URL`` (for the local cluster of ``hasoub-local-postgres.sh``:
``postgresql://hasoub@127.0.0.1:55432/postgres``) turns it on, and ``uv`` must be
on the PATH. The service roles are the ones of ``docker/postgres/initdb``
(``candidate_svc`` and ``ai_matching_svc``; password ``CROSS_SERVICE_DB_PASSWORD``,
default ``changeme``).
"""

import asyncio
import contextlib
import json
import os
import shutil
import socket
import subprocess
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import asyncpg
import httpx
import pytest
import uvicorn
from fastapi import FastAPI, Header, HTTPException

ADMIN_URL = os.environ.get("CROSS_SERVICE_ADMIN_URL")
DB_PASSWORD = os.environ.get("CROSS_SERVICE_DB_PASSWORD", "changeme")
requires_stack = pytest.mark.skipif(
    not ADMIN_URL or shutil.which("uv") is None,
    reason="CROSS_SERVICE_ADMIN_URL not set (or uv missing); skipping cross-service test",
)

AI_DIR = Path(__file__).resolve().parents[2]
CANDIDATE_DIR = AI_DIR.parent / "candidate-service"
INTERNAL_KEY = "cross-service-internal-key"

CANDIDATE_TOKEN = "token-layla"
ADMIN_TOKEN = "token-admin"
ACCOUNTS = {
    CANDIDATE_TOKEN: ("acc-layla", "Candidate"),
    ADMIN_TOKEN: ("acc-admin", "HL_Admin"),
}


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


async def eventually[T](
    probe: Callable[[], Awaitable[T | None | bool]], what: str, timeout: float = 40.0
) -> T:
    """Poll ``probe`` until it returns something truthy; fail naming ``what``."""
    deadline = time.monotonic() + timeout
    while True:
        value = await probe()
        if value:
            return value  # type: ignore[return-value]
        if time.monotonic() > deadline:
            raise AssertionError(f"timed out after {timeout:.0f}s waiting for: {what}")
        await asyncio.sleep(0.3)


def _fake_identity() -> FastAPI:
    app = FastAPI()

    @app.get("/auth/me")
    async def me(authorization: str | None = Header(default=None)) -> dict[str, str]:
        token = (authorization or "").removeprefix("Bearer ").strip()
        if token not in ACCOUNTS:
            raise HTTPException(status_code=401)
        account, role = ACCOUNTS[token]
        return {"id": account, "role": role}

    return app


@dataclass
class Stack:
    candidate_url: str
    ai_url: str
    candidate_dsn: str  # asyncpg DSNs, as the admin role: for inspecting and seeding
    ai_dsn: str
    _processes: dict[str, subprocess.Popen[bytes]]
    _env: dict[str, dict[str, str]]
    _logs: dict[str, Path]
    _identity_url: str

    # --- the two services -------------------------------------------------------

    def start(self, name: str) -> None:
        directory = CANDIDATE_DIR if name == "candidate" else AI_DIR
        port = int(self._env[name]["PORT"])
        log = self._logs[name].open("wb")
        self._processes[name] = subprocess.Popen(
            [
                "uv",
                "run",
                "--project",
                str(directory),
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
            ],  # fmt: skip
            cwd=directory,
            env=self._env[name],
            stdout=log,
            stderr=subprocess.STDOUT,
        )

    async def wait_live(self, name: str) -> None:
        url = (self.candidate_url if name == "candidate" else self.ai_url) + "/health/live"

        async def probe() -> bool:
            process = self._processes[name]
            assert process.poll() is None, f"{name} exited:\n{self.log_tail(name)}"
            try:
                async with httpx.AsyncClient(timeout=2) as client:
                    return (await client.get(url)).status_code == 200
            except httpx.HTTPError:
                return False

        await eventually(probe, f"{name}-service to answer /health/live", timeout=60)

    def log_tail(self, name: str, lines: int = 40) -> str:
        text = self._logs[name].read_text(errors="replace").splitlines()
        return "\n".join(text[-lines:])

    # --- direct database access ---------------------------------------------------

    async def ai_value(self, sql: str, *args: Any) -> Any:
        connection = await asyncpg.connect(self.ai_dsn)
        try:
            return await connection.fetchval(sql, *args)
        finally:
            await connection.close()

    async def ai_rows(self, sql: str, *args: Any) -> list[asyncpg.Record]:
        connection = await asyncpg.connect(self.ai_dsn)
        try:
            return await connection.fetch(sql, *args)
        finally:
            await connection.close()

    async def insert_candidate(
        self,
        *,
        account: str,
        name: str,
        email: str,
        phone: str,
        key_skills: list[str],
        location: str = "Haifa",
        state: str = "Approved_Active",
    ) -> str:
        """A registered candidate as candidate-service's registration would leave one."""
        record_id = str(uuid.uuid4())
        connection = await asyncpg.connect(self.candidate_dsn)
        try:
            await connection.execute(
                """
                INSERT INTO candidate_record (id, account_identifier, is_current, full_name,
                    contact_email, phone_number, location, years_experience, desired_title,
                    key_skills, preferred_languages, summary, lifecycle_state)
                VALUES ($1, $2, true, $3, $4, $5, $6, 3, 'Backend Developer', $7::jsonb,
                    '["ar","he","en"]'::jsonb, 'Invented profile for a test.',
                    $8::candidate_lifecycle_state)
                """,
                uuid.UUID(record_id), account, name, email, phone, location,
                json.dumps(key_skills), state,
            )  # fmt: skip
        finally:
            await connection.close()
        return record_id


def _run_alembic(directory: Path, database_url: str) -> None:
    env = _clean_env()
    env["DATABASE_URL"] = database_url
    result = subprocess.run(
        ["uv", "run", "--project", str(directory), "alembic", "upgrade", "head"],
        cwd=directory,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 0, f"alembic failed in {directory.name}:\n{result.stderr[-2000:]}"


def _clean_env() -> dict[str, str]:
    """This process's environment without anything that points at another virtualenv."""
    env = {k: v for k, v in os.environ.items() if k not in {"VIRTUAL_ENV", "PYTHONPATH"}}
    env["PYTHONUNBUFFERED"] = "1"
    return env


@contextlib.asynccontextmanager
async def running_stack(tmp_path: Path) -> AsyncIterator[Stack]:
    """Create two databases and a fake identity-service; yield the stack; tear it all down.

    The services are not started here: the test seeds the candidate database first,
    then calls ``stack.start("candidate")`` and ``stack.start("ai")``.
    """
    assert ADMIN_URL is not None
    admin = urlparse(ADMIN_URL)
    host, port = admin.hostname or "127.0.0.1", admin.port or 5432
    suffix = uuid.uuid4().hex[:8]
    names = {"candidate": f"xs_candidate_{suffix}", "ai": f"xs_ai_{suffix}"}
    admin_dsn = ADMIN_URL.replace("postgresql+asyncpg://", "postgresql://")
    roles = {"candidate": "candidate_svc", "ai": "ai_matching_svc"}

    def dsn(name: str) -> str:
        return f"{admin.scheme.split('+')[0]}://{admin.username}@{host}:{port}/{names[name]}"

    def service_url(name: str) -> str:
        return f"postgresql+asyncpg://{roles[name]}:{DB_PASSWORD}@{host}:{port}/{names[name]}"

    connection = await asyncpg.connect(admin_dsn)
    try:
        for key, database in names.items():
            await connection.execute(f'CREATE DATABASE "{database}" OWNER "{roles[key]}"')
    finally:
        await connection.close()
    created = True

    identity_port, candidate_port, ai_port = _free_port(), _free_port(), _free_port()
    identity_url = f"http://127.0.0.1:{identity_port}"
    candidate_url = f"http://127.0.0.1:{candidate_port}"
    ai_url = f"http://127.0.0.1:{ai_port}"
    server = uvicorn.Server(
        uvicorn.Config(_fake_identity(), host="127.0.0.1", port=identity_port, log_level="warning")
    )
    identity_task = asyncio.create_task(server.serve())
    processes: dict[str, subprocess.Popen[bytes]] = {}
    try:
        ai_admin = await asyncpg.connect(dsn("ai"))
        try:
            await ai_admin.execute("CREATE EXTENSION IF NOT EXISTS vector")
        finally:
            await ai_admin.close()
        await asyncio.gather(
            asyncio.to_thread(_run_alembic, CANDIDATE_DIR, service_url("candidate")),
            asyncio.to_thread(_run_alembic, AI_DIR, service_url("ai")),
        )
        local = {
            "INTERNAL_SERVICE_KEY": INTERNAL_KEY,
            "IDENTITY_SERVICE_BASE_URL": identity_url,
            "APP_ENV": "dev",
        }
        env_candidate = {
            **_clean_env(), **local,
            "PORT": str(candidate_port),
            "DATABASE_URL": service_url("candidate"),
            "AI_MATCHING_SERVICE_BASE_URL": ai_url,
            # Required since the threads spec: links in notification emails.
            "FRONTEND_BASE_URL": "http://localhost:5173",
            "OBJECT_STORE_LOCATION": str(tmp_path / "cv-store"),
        }  # fmt: skip
        env_ai = {
            **_clean_env(), **local,
            "PORT": str(ai_port),
            "DATABASE_URL": service_url("ai"),
            "CANDIDATE_SERVICE_BASE_URL": candidate_url,
            # The local providers: no network to any provider (8.2, 8.3).
            "JOB_SOURCE_KIND": "fixture",
            "NOTES_SOURCE_KIND": "none",
            "EMBEDDING_CLIENT_KIND": "local",
            "MODEL_CLIENT_KIND": "stub",
            "QUEUE_KIND": "local",
            "MATCH_RECONCILE_INTERVAL_SECONDS": "3600",
        }  # fmt: skip
        logs = {"candidate": tmp_path / "candidate.log", "ai": tmp_path / "ai.log"}
        stack = Stack(
            candidate_url=candidate_url,
            ai_url=ai_url,
            candidate_dsn=dsn("candidate"),
            ai_dsn=dsn("ai"),
            _processes=processes,
            _env={"candidate": env_candidate, "ai": env_ai},
            _logs=logs,
            _identity_url=identity_url,
        )
        await eventually(lambda: _identity_started(server), "the fake identity-service", timeout=10)
        yield stack
    finally:
        for process in processes.values():
            process.terminate()
        for process in processes.values():
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
        server.should_exit = True
        with contextlib.suppress(Exception):
            await asyncio.wait_for(identity_task, timeout=10)
        if created:
            connection = await asyncpg.connect(admin_dsn)
            try:
                for database in names.values():
                    await connection.execute(f'DROP DATABASE IF EXISTS "{database}" WITH (FORCE)')
            finally:
                await connection.close()


async def _identity_started(server: uvicorn.Server) -> bool:
    return bool(server.started)


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
