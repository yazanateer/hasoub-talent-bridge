"""Runs inside a Service's task, against a restored database (infra-baseline 4.5).

restore-check.sh starts one task per Service with this file as its command. The task has
the Service's own settings, so its DATABASE_URL names the original database; this swaps
the host for RESTORE_HOST, the restored instance, and then checks what a restore must
leave true (requirements 3.10, 3.11):

  - the migrations report no pending change: `alembic current` shows the same revisions
    as `alembic heads`;
  - the Service starts and /health/ready answers 200, which it does only when it can
    reach its database.

It prints no setting and no URL: only the host it was given and revision ids. Exit code:
0 both hold, 1 a migration is pending, 2 the Service is not ready, 3 it could not tell.
"""

import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

from sqlalchemy.engine import make_url

REVISION = re.compile(r"^([\w-]+)(?: \(head\))?\s*$", re.MULTILINE)
READY_URL = "http://127.0.0.1:8000/health/ready"
READY_TIMEOUT_SECONDS = int(os.environ.get("READY_TIMEOUT_SECONDS", "90"))


def revisions(*command: str) -> set[str]:
    done = subprocess.run(command, capture_output=True, text=True, check=False)
    if done.returncode != 0:
        print(f"{' '.join(command)} failed: {done.stderr[-400:]}", flush=True)
        raise SystemExit(3)
    return set(REVISION.findall(done.stdout))


def migrations_ok() -> bool:
    heads = revisions("alembic", "heads")
    current = revisions("alembic", "current")
    if not heads:
        print("alembic heads shows no revision", flush=True)
        raise SystemExit(3)
    if heads == current:
        print(f"migrations: at head {', '.join(sorted(heads))}", flush=True)
        return True
    print(
        f"migrations: PENDING. Database at {', '.join(sorted(current)) or 'no revision'}; "
        f"head is {', '.join(sorted(heads))}",
        flush=True,
    )
    return False


def ready() -> bool:
    server = subprocess.Popen(
        ["uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
    )
    try:
        deadline = time.monotonic() + READY_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            if server.poll() is not None:
                print("ready: the Service stopped while starting", flush=True)
                return False
            try:
                with urllib.request.urlopen(READY_URL, timeout=5) as response:
                    if response.status == 200:
                        print("ready: /health/ready answers 200", flush=True)
                        return True
            except (urllib.error.URLError, OSError):
                pass  # 503 while the database is out of reach, or not listening yet
            time.sleep(2)
        print(f"ready: no 200 from /health/ready in {READY_TIMEOUT_SECONDS}s", flush=True)
        return False
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()


def main() -> int:
    host = os.environ["RESTORE_HOST"]
    url = make_url(os.environ["DATABASE_URL"]).set(host=host)
    os.environ["DATABASE_URL"] = url.render_as_string(hide_password=False)
    print(f"restored database host: {host}", flush=True)

    migrated = migrations_ok()
    served = ready()
    print(f"RESULT migrations={'ok' if migrated else 'pending'} ready={'ok' if served else 'no'}", flush=True)
    if not migrated:
        return 1
    return 0 if served else 2


if __name__ == "__main__":
    sys.exit(main())
