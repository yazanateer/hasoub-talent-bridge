"""Flow A, "Match my CV", end to end on the local stack (public-job-board-cv-match 13.1).

A Visitor reads the public board with no session and can leave no CV behind; the person
registers, verifies the email, creates the candidate record, uploads and confirms a CV,
and reads their own Matches. A Candidate who is not Approved_Active is refused on apply
and on a referral request, and nothing is created. Black box: HTTP only, no AWS, no SQS.
Skipped without a local stack (``harness.require_local_stack``).

Run from any service directory: ``DATABASE_URL=1 uv run pytest
../../tests/e2e/public_jobs/test_match_my_cv_e2e.py -m e2e``.
"""

import io
import re
import sys
import time
import uuid
import zipfile
from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from harness import PASSWORD, SEED_ADMIN_PASSWORD, CaughtEmail, Stack, start_stack  # noqa: E402

pytestmark = pytest.mark.e2e

ADMIN_EMAIL = "e2e-match-my-cv-admin@example.com"
SERVICES = ["identity", "candidate", "job", "application", "ai_matching"]
WAIT_SECONDS = 120.0
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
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


CV = _docx(
    "Sara Haddad\nFrontend developer, Haifa\n"
    "Skills: React, TypeScript, JavaScript, CSS, Python\n"
    "Experience: 2 years building web applications with React."
)


def _until(what: str, check: Any) -> Any:
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        value = check()
        if value:
            return value
        if time.monotonic() > deadline:
            raise AssertionError(f"timed out waiting for {what}")
        time.sleep(2)


def _ok(response: httpx.Response, *codes: int) -> Any:
    assert response.status_code in (codes or (200,)), response.text
    return response.json()


def _email_text(caught: CaughtEmail) -> str:
    parts = caught.message.walk() if caught.message.is_multipart() else [caught.message]
    texts: list[str] = []
    for part in parts:
        payload = part.get_payload(decode=True)
        if isinstance(payload, bytes):
            texts.append(payload.decode(part.get_content_charset() or "utf-8", "replace"))
    return "\n".join(texts)


@pytest.fixture(scope="module")
def stack() -> Iterator[Stack]:
    envs = {
        "identity": {
            "TOKEN_NOTIFIER": "email",
            "SEED_ADMIN_EMAIL": ADMIN_EMAIL,
            "SEED_ADMIN_PASSWORD": SEED_ADMIN_PASSWORD,
        },
        "candidate": {"REMINDER_TRIGGER": "disabled"},
        "job": {"EXPIRY_SWEEP_TRIGGER": "disabled"},
        "application": {"SWEEP_TRIGGER": "disabled"},
        "ai_matching": {"MATCH_RECONCILE_INTERVAL_SECONDS": "5"},
    }
    with start_stack(SERVICES, envs, from_env_example=True) as running:
        yield running


@pytest.fixture(scope="module")
def admin(stack: Stack) -> dict[str, str]:
    session: dict[str, str] = stack.login(ADMIN_EMAIL, SEED_ADMIN_PASSWORD)
    return session


def _referral_job(stack: Stack, admin: dict[str, str]) -> str:
    """An approved Referrer's open Referral_Job whose text overlaps the test CV."""
    referrer_id, address = stack.create_account(admin, "Referrer")
    referrer = stack.login(address)
    _ok(
        stack.identity.post(
            "/referrers/me/profile",
            json={"full_name": "Rami E2E", "company_name": "Acme", "job_title": "Staff Engineer"},
            headers=referrer,
        ),
        200,
        201,
    )
    _ok(stack.identity.post(f"/admin/referrers/{referrer_id}/approve", headers=admin))
    job = _ok(
        stack.job.post(
            "/referrer/jobs",
            json={
                "title": "Frontend Developer",
                "company_name": "Acme",
                "location": "Haifa",
                "employment_type": "Full_Time",
                "seniority": "Mid",
                "description": "Build web applications with React and TypeScript.",
                "required_skills": ["React", "TypeScript", "JavaScript"],
                "application_link": "https://acme.example/jobs/match-my-cv-e2e",
                "expiry_date": (date.today() + timedelta(days=30)).isoformat(),
            },
            headers=referrer,
        ),
        201,
    )
    return str(job["id"])


def _register_and_verify(stack: Stack) -> tuple[str, dict[str, str]]:
    address = f"e2e-matchcv-{uuid.uuid4().hex[:10]}@example.com"
    _ok(
        stack.identity.post(
            "/auth/register",
            json={"email": address, "password": PASSWORD, "role": "Candidate"},
        ),
        201,
    )

    def token() -> str | None:
        for caught in stack.smtp.to(address):
            found = re.search(r"verify-email\?token=([A-Za-z0-9_\-.~%]+)", _email_text(caught))
            if found:
                return found.group(1)
        return None

    verified = stack.identity.post("/auth/verify-email", json={"token": _until("the email", token)})
    assert verified.status_code == 200, verified.text
    return address, stack.login(address)


def test_match_my_cv_flow(stack: Stack, admin: dict[str, str]) -> None:
    job_id = _referral_job(stack, admin)

    # A Visitor (no Authorization header) reads the board and a job page (Flow A start).
    board = _ok(stack.job.get("/public/jobs", params={"limit": 100}))
    assert any(item["id"] == job_id for item in board["items"])
    page = stack.job.get(f"/public/jobs/{job_id}")
    assert page.status_code == 200 and set(page.json()) == PUBLIC_KEYS

    # Nothing about a CV exists before sign-in (2.2): the CV and matches routes refuse.
    refused = stack.candidate.post("/candidates/me/cv", files={"file": ("cv.docx", CV, DOCX)})
    assert refused.status_code == 401, refused.text
    assert stack.ai_matching.get("/matches/me", params={"lang": "en"}).status_code == 401
    assert stack.ai_matching.get(f"/matches/me/jobs/{job_id}").status_code == 401

    # Register, verify the email, sign in and create the candidate record.
    address, session = _register_and_verify(stack)
    record = _ok(
        stack.candidate.post(
            "/candidates",
            json={
                "full_name": "Sara Haddad",
                "contact_email": address,
                "phone_number": "+972500000001",
                "location": "Haifa",
                "years_experience": 2,
            },
            headers=session,
        ),
        200,
        201,
    )

    # No CV, no Confirmed_CV: no match entries (5.2).
    before = stack.ai_matching.get("/matches/me", params={"lang": "en"}, headers=session)
    assert before.status_code != 200 or before.json() in ([], {}) or not before.json()

    # Upload and confirm the CV in the existing flow.
    uploaded = stack.candidate.post(
        "/candidates/me/cv", files={"file": ("cv.docx", CV, DOCX)}, headers=session
    )
    assert uploaded.status_code in (200, 201, 202), uploaded.text

    def parsed() -> dict[str, Any] | None:
        document = stack.candidate.get("/candidates/me/cv", headers=session).json()
        for version in document.get("versions", []):
            if version.get("is_current") and version["parse_status"] in ("Parsed", "Confirmed"):
                return dict(version)
        return None

    version = _until("the CV to be parsed", parsed)
    if version["parse_status"] == "Parsed":
        _ok(
            stack.candidate.post(
                f"/candidates/me/cv/versions/{version['id']}/confirm",
                json={"corrections": {}},
                headers=session,
            )
        )

    # Own Matches appear once the CV is confirmed, with a band (6.2).
    def matches() -> list[dict[str, Any]] | None:
        body = stack.ai_matching.get("/matches/me", params={"lang": "en"}, headers=session).json()
        return body if isinstance(body, list) and body else None

    own = _until("the candidate's matches", matches)
    assert all(entry["job"]["job_id"] for entry in own)
    one = _ok(
        stack.ai_matching.get(
            f"/matches/me/jobs/{own[0]['job']['job_id']}", params={"lang": "en"}, headers=session
        )
    )
    assert one["band"] in ("Recommended", "Possible_Fit", "Stretch")

    # A different Candidate never sees them (6.2).
    _, other = _register_and_verify(stack)
    other_view = stack.ai_matching.get("/matches/me", params={"lang": "en"}, headers=other)
    assert other_view.status_code != 200 or not other_view.json()

    # Flow A leaves the lifecycle untouched (5.7): still Registered, not approved.
    state = _ok(stack.candidate.get(f"/admin/candidates/{record['id']}", headers=admin))
    assert state["lifecycle_state"] == "Registered"

    # The Unapproved_Candidate is refused on apply and on a referral request (9.6, 15.7).
    applied = stack.application.post(
        "/candidate/applications", json={"job_id": job_id}, headers=session
    )
    assert applied.status_code == 403, applied.text
    assert applied.json()["error"]["code"] == "apply_not_available"

    requested = stack.application.post(
        "/candidate/referral-requests",
        json={"job_id": job_id, "consent_acknowledgement": True},
        headers=session,
    )
    assert requested.status_code == 403, requested.text
    assert requested.json()["error"]["code"] == "referral_not_available"

    # ... and nothing was created.
    assert (
        stack.application.get(
            f"/candidate/referral-requests/by-job/{job_id}", headers=session
        ).status_code
        == 404
    )
    still = _ok(stack.candidate.get(f"/admin/candidates/{record['id']}", headers=admin))
    assert still["lifecycle_state"] == "Registered"
