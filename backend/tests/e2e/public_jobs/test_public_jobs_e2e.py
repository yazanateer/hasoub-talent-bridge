"""A Visitor reads the board; a not-yet-approved Candidate reads a job with their
band and cannot apply (public-job-board 1.1, 3.6, 3.9, 5.1).

Black box: all five services run through ``harness.start_stack`` on dedicated
``*_e2e`` databases (see ../threads/README.md and ../demo for creating them), the
demo tool seeds the dataset as its own process, and everything else is HTTP.
Run from any service directory: ``DATABASE_URL=1 uv run pytest
../../tests/e2e/public_jobs -m e2e``.
"""

import io
import os
import subprocess
import time
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from harness import SERVICE_DIRS, Stack, base_url, database_url, start_stack

pytestmark = pytest.mark.e2e

DEMO_DIR = Path(__file__).resolve().parents[3] / "demo"
DEMO_PASSWORD = "e2e-demo-password-1"
SERVICES = ["identity", "candidate", "job", "application", "ai_matching"]
# demo/dataset.py: a Registered candidate with no CV yet.
REGISTERED = "demo.candidate.1@example.org"
WAIT_SECONDS = 120.0
PUBLIC_KEYS = {
    "id",
    "title",
    "company_name",
    "location",
    "is_remote",
    "employment_type",
    "seniority",
    "description",
    "required_skills",
    "expiry_date",
    "referral_available",
}


def _demo_seed(stack: Stack) -> None:
    env = {
        k: v
        for k, v in os.environ.items()
        if k in ("PATH", "HOME", "UV_CACHE_DIR", "LANG", "TMPDIR", "SYSTEMROOT")
    }
    env.update(
        {"DEMO_PASSWORD": DEMO_PASSWORD, "APP_ENV": "dev", "DEMO_WAIT_SECONDS": "120"}
    )
    for svc in SERVICES:
        name = SERVICE_DIRS[svc]
        env[name.upper().replace("-", "_").replace("_SERVICE", "") + "_SERVICE_URL"] = (
            base_url(stack.ports[svc])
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


def _docx(text: str) -> bytes:
    """A minimal valid .docx with one paragraph per line (stdlib only)."""
    paragraphs = "".join(
        f'<w:p><w:r><w:t xml:space="preserve">{line}</w:t></w:r></w:p>'
        for line in text.splitlines()
    )
    files = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" '
            'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/'
            'vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            "</Types>"
        ),
        "_rels/.rels": (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/'
            '2006/relationships/officeDocument" Target="word/document.xml"/>'
            "</Relationships>"
        ),
        "word/document.xml": (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body>{paragraphs}</w:body></w:document>"
        ),
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def _until(what: str, check: Any) -> Any:
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        value = check()
        if value:
            return value
        if time.monotonic() > deadline:
            raise AssertionError(f"timed out waiting for {what}")
        time.sleep(2)


@pytest.fixture(scope="module")
def stack() -> Iterator[Stack]:
    envs = {
        "identity": {
            "SEED_ADMIN_EMAIL": "demo.admin@example.org",
            "SEED_ADMIN_PASSWORD": DEMO_PASSWORD,
            "TOKEN_NOTIFIER": "logging",
        },
        "candidate": {"REMINDER_TRIGGER": "disabled"},
        "job": {"EXPIRY_SWEEP_TRIGGER": "disabled"},
        "ai_matching": {"MATCH_RECONCILE_INTERVAL_SECONDS": "5"},
    }
    with start_stack(
        SERVICES, envs, seed_admin=False, from_env_example=True
    ) as running:
        _demo_seed(running)
        yield running


def test_visitor_board_then_registered_candidate_sees_band_not_apply(
    stack: Stack,
) -> None:
    # A Visitor: no Authorization header at all.
    board = stack.job.get("/public/jobs", params={"limit": 100})
    assert board.status_code == 200, board.text
    items = board.json()["items"]
    assert items, "the demo dataset has open jobs"
    job_id = items[0]["id"]
    page = stack.job.get(f"/public/jobs/{job_id}")
    assert page.status_code == 200 and set(page.json()) == PUBLIC_KEYS
    assert "set-cookie" not in page.headers

    # A Registered candidate signs in, uploads and confirms a CV.
    session = stack.login(REGISTERED, DEMO_PASSWORD)
    uploaded = stack.candidate.post(
        "/candidates/me/cv",
        files={
            "file": (
                "cv.docx",
                _docx(
                    "Sara Haddad\nFrontend developer, Haifa\n"
                    "Skills: React, TypeScript, JavaScript, CSS, Python\n"
                    "Experience: 2 years building web applications with React."
                ),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        headers=session,
    )
    assert uploaded.status_code in (200, 201, 202), uploaded.text

    def parsed() -> dict[str, Any] | None:
        document = stack.candidate.get("/candidates/me/cv", headers=session).json()
        for version in document.get("versions", []):
            if version.get("is_current") and version["parse_status"] in (
                "Parsed",
                "Confirmed",
            ):
                return dict(version)
        return None

    version = _until("the CV to be parsed", parsed)
    if version["parse_status"] == "Parsed":
        confirmed = stack.candidate.post(
            f"/candidates/me/cv/versions/{version['id']}/confirm",
            json={"corrections": {}},
            headers=session,
        )
        assert confirmed.status_code == 200, confirmed.text

    # Browsing stays closed before approval (3.6) ...
    browse = stack.job.get(f"/candidate/jobs/{job_id}", headers=session)
    assert browse.status_code == 403
    assert browse.json()["error"]["code"] == "browsing_not_available"

    # ... but the candidate's own matches are there once the CV is confirmed (3.9).
    def matches() -> list[dict[str, Any]] | None:
        body = stack.ai_matching.get(
            "/matches/me", params={"lang": "en"}, headers=session
        ).json()
        return body if isinstance(body, list) and body else None

    own = _until("the candidate's matches", matches)
    first = own[0]["job"]["job_id"]
    one = stack.ai_matching.get(
        f"/matches/me/jobs/{first}", params={"lang": "en"}, headers=session
    )
    assert one.status_code == 200 and one.json()["band"] in (
        "Recommended",
        "Possible_Fit",
        "Stretch",
    )

    # Applying is still refused before approval.
    applied = stack.application.post(
        "/candidate/applications", json={"job_id": job_id}, headers=session
    )
    assert applied.status_code in (403, 409), applied.text
