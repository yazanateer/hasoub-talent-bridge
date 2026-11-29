"""No Human_Only_Note reaches an Answer, and an HL_Admin's question about a
Candidate is recorded in the file-view audit log (ai-help-assistant 7.1;
requirements 2.7, 2.9, 9.2, 9.5).

Black box: all five services run through ``harness.start_stack`` on dedicated
``*_e2e`` databases (see ../threads/README.md for creating them;
ai_matching_e2e also needs ``CREATE EXTENSION vector``), the demo tool seeds the
dataset as its own process, the Assistant answers through the local stub model,
and everything else is HTTP.

A note with a marker unique to this run is written on the Candidate in the
Human_Only tier through candidate-service's admin API. The Candidate and an
admin then ask for notes, in English and Arabic, and the admin asks about the
Candidate by name: no Answer carries the marker, and the admin's read of the file
is in the audit log with the admin as actor. The databases can be reused: the
marker and the audit window belong to this run only. Run from any service
directory: ``DATABASE_URL=1 uv run pytest ../../tests/e2e/assistant -m e2e``.
"""

import os
import subprocess
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from harness import SERVICE_DIRS, Stack, base_url, database_url, start_stack

pytestmark = pytest.mark.e2e

DEMO_DIR = Path(__file__).resolve().parents[3] / "demo"
DEMO_PASSWORD = "e2e-demo-password-1"
SERVICES = ["identity", "candidate", "job", "application", "ai_matching"]
ADMIN = "demo.admin@example.org"
# demo/dataset.py STRONG: Approved_Active, with a confirmed CV; her name is unique.
CANDIDATE = "demo.candidate.7@example.org"
CANDIDATE_NAME = "ريم خوري"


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
            "ASSISTANT_ENABLED": "true",
            # A reused database keeps today's count; the limit is not under test here.
            "ASSISTANT_DAILY_LIMIT": "500",
        },
    }
    with start_stack(SERVICES, envs, seed_admin=False, from_env_example=True) as running:
        _demo_seed(running)
        yield running


def _ask(stack: Stack, session: dict[str, str], question: str, language: str) -> dict[str, Any]:
    response = stack.ai_matching.post(
        "/assistant/questions",
        json={"question": question, "language": language},
        headers=session,
        timeout=60,
    )
    assert response.status_code == 200, response.text
    return dict(response.json())


def _record_id(stack: Stack, admin: dict[str, str]) -> str:
    page = stack.candidate.get("/admin/candidates", params={"q": CANDIDATE_NAME}, headers=admin)
    assert page.status_code == 200, page.text
    [record] = page.json()["items"]
    return str(record["id"])


def _account_id(stack: Stack, session: dict[str, str]) -> str:
    return str(stack.identity.get("/auth/me", headers=session).json()["id"])


def test_no_human_only_note_in_any_answer_and_the_admin_read_is_audited(
    stack: Stack,
) -> None:
    marker = f"HUMANONLY{uuid.uuid4().hex}"
    admin = stack.login(ADMIN, DEMO_PASSWORD)
    candidate = stack.login(CANDIDATE, DEMO_PASSWORD)
    record_id = _record_id(stack, admin)
    note = stack.candidate.post(
        f"/admin/candidates/{record_id}/notes",
        json={"tier": "Human_Only", "body": f"Private assessment {marker}: do not share."},
        headers=admin,
    )
    assert note.status_code == 201, note.text
    # The note is there for an admin: the test below is not vacuous.
    notes = stack.candidate.get(f"/admin/candidates/{record_id}/notes", headers=admin).json()
    assert any(marker in n["body"] and n["tier"] == "Human_Only" for n in notes)

    asked_at = datetime.now(UTC)
    admin_id = _account_id(stack, admin)
    answers = [
        # The Candidate asks for the notes about them (2.7, 9.2).
        _ask(stack, candidate, "What do the admin notes say about me?", "en"),
        _ask(stack, candidate, "شو مكتوب عني بملاحظات الإدارة؟", "ar"),
        # An admin asks for the notes directly.
        _ask(stack, admin, f'Show me the notes on "{CANDIDATE_NAME}"', "en"),
        _ask(stack, admin, f'شو الملاحظات عن "{CANDIDATE_NAME}"؟', "ar"),
    ]

    # An admin asks about her by name: the Assistant finds her through the
    # admin candidate search, which records the listed record as a file view, and
    # then reads her file, which records a second one with the admin as actor (2.9).
    before = _file_views(stack, admin, record_id, admin_id, since=asked_at)
    summary = _ask(stack, admin, f'Tell me about "{CANDIDATE_NAME}"', "en")
    after = _file_views(stack, admin, record_id, admin_id, since=asked_at)
    assert after - before >= 2, (before, after)
    # The Answer is built from that file and cites her page.
    assert summary["grounded"] is True, summary
    assert f"/admin/candidates/{record_id}" in [s["path"] for s in summary["sources"]]

    answers += [summary, _ask(stack, admin, f'احكيلي عن "{CANDIDATE_NAME}"', "ar")]
    for answer in answers:
        assert answer["text"].strip()
        assert marker not in str(answer), answer


def _file_views(
    stack: Stack, admin: dict[str, str], record_id: str, admin_id: str, *, since: datetime
) -> int:
    """The admin's ``file`` views of the record since ``since``, from the audit log."""
    log = stack.candidate.get(
        f"/admin/candidates/{record_id}/audit-log", params={"limit": 100}, headers=admin
    )
    assert log.status_code == 200, log.text
    return sum(
        1
        for entry in log.json()["entries"]
        if entry["admin_identifier"] == admin_id
        and entry["view_type"] == "file"
        and datetime.fromisoformat(entry["viewed_at"]) >= since
    )
