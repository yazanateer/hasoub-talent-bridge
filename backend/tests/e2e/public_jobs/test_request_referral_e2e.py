"""Flow B: a Visitor reads a public Referral_Job, signs in and asks for a referral
(public-job-board-cv-match 7.6, 8.2, 8.3, 8.5, 9.6, 15.1, 15.8).

An Approved_Candidate can request; an Unapproved_Candidate is refused with nothing
created; no response in the flow carries a Referrer name, contact, link or identifier.
Black box over HTTP on the local stack (``harness.start_stack``); skipped without it.
No AWS credential or resource.

Run from any service directory: ``DATABASE_URL=1 uv run pytest
../../tests/e2e/public_jobs/test_request_referral_e2e.py -m e2e``.
"""

import json
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import pytest
from harness import SEED_ADMIN_PASSWORD, Stack, start_stack

pytestmark = pytest.mark.e2e

SEED_ADMIN_EMAIL = "e2e-request-referral-admin@example.com"
SERVICES = ["identity", "candidate", "job", "application"]
REFERRER_NAME = "Rafiq Uniquereferrer"
REFERRAL_LINK = "https://acme.example/jobs/flow-b-referral-link"
JOB_TITLE = "Flow B Platform Engineer"


@pytest.fixture(scope="module")
def stack() -> Iterator[Stack]:
    envs = {
        "identity": {
            "TOKEN_NOTIFIER": "logging",
            "SEED_ADMIN_EMAIL": SEED_ADMIN_EMAIL,
            "SEED_ADMIN_PASSWORD": SEED_ADMIN_PASSWORD,
        },
        "candidate": {
            "REMINDER_TRIGGER": "disabled",
            "AI_MATCHING_SERVICE_BASE_URL": "http://127.0.0.1:9",
        },
        "job": {"EXPIRY_SWEEP_TRIGGER": "disabled"},
        "application": {"SWEEP_TRIGGER": "disabled"},
    }
    with start_stack(SERVICES, envs, from_env_example=True) as running:
        yield running


@pytest.fixture(scope="module")
def admin(stack: Stack) -> dict[str, str]:
    return stack.login(SEED_ADMIN_EMAIL, SEED_ADMIN_PASSWORD)


def _ok(response: httpx.Response, *codes: int) -> Any:
    assert response.status_code in (codes or (200,)), response.text
    return response.json()


def _register_record(stack: Stack, session: dict[str, str], address: str) -> str:
    record = _ok(
        stack.candidate.post(
            "/candidates",
            json={
                "full_name": "Dana Flow",
                "contact_email": address,
                "phone_number": "+972500000000",
                "location": "Haifa",
                "years_experience": 3,
            },
            headers=session,
        ),
        200,
        201,
    )
    return str(record["id"])


def _approved_candidate(stack: Stack, admin: dict[str, str]) -> tuple[str, dict[str, str]]:
    account_id, address = stack.create_account(admin, "Candidate")
    session = stack.login(address)
    rid = _register_record(stack, session, address)
    _ok(stack.candidate.post(f"/admin/candidates/{rid}/review", headers=admin))
    start = (datetime.now(UTC) + timedelta(days=3)).replace(
        hour=9, minute=0, second=0, microsecond=0
    )
    _ok(
        stack.candidate.post(
            f"/admin/candidates/{rid}/scheduling-requests",
            json={
                "slots": [
                    {"start": start.isoformat(), "duration_minutes": 45},
                    {"start": (start + timedelta(days=1)).isoformat(), "duration_minutes": 45},
                ],
                "format": {"kind": "video", "detail": "https://meet.example.org/e2e"},
            },
            headers=admin,
        ),
        200,
        201,
    )
    request = _ok(stack.candidate.get("/candidates/me/scheduling-request", headers=session))
    _ok(
        stack.candidate.post(
            f"/candidates/me/scheduling-requests/{request['id']}/select",
            json={"slot_id": request["slots"][0]["id"]},
            headers=session,
        ),
        200,
        201,
    )
    _ok(stack.candidate.post(f"/admin/candidates/{rid}/approve", headers=admin))
    state = _ok(stack.candidate.get(f"/admin/candidates/{rid}", headers=admin))
    assert state["lifecycle_state"] == "Approved_Active"
    return account_id, session


def _unapproved_candidate(stack: Stack, admin: dict[str, str]) -> tuple[str, dict[str, str]]:
    """Signed in with a candidate record, still Registered (not approved)."""
    account_id, address = stack.create_account(admin, "Candidate")
    session = stack.login(address)
    _register_record(stack, session, address)
    return account_id, session


def _referral_job(stack: Stack, admin: dict[str, str]) -> tuple[str, str, str]:
    """An open Referral_Job; returns (job id, referrer account id, referrer email)."""
    referrer_id, address = stack.create_account(admin, "Referrer")
    referrer = stack.login(address)
    _ok(
        stack.identity.post(
            "/referrers/me/profile",
            json={
                "full_name": REFERRER_NAME,
                "company_name": "Acme",
                "job_title": "Staff Engineer",
            },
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
                "title": JOB_TITLE,
                "company_name": "Acme",
                "location": "Haifa",
                "employment_type": "Full_Time",
                "seniority": "Mid",
                "description": "Build the platform.",
                "application_link": REFERRAL_LINK,
                "expiry_date": (date.today() + timedelta(days=30)).isoformat(),
            },
            headers=referrer,
        ),
        201,
    )
    return str(job["id"]), referrer_id, address


def _requests_for(stack: Stack, admin: dict[str, str], job_id: str, account_id: str) -> int:
    page = _ok(
        stack.application.get(
            "/admin/referral-requests",
            params={"job_id": job_id, "candidate_account_id": account_id},
            headers=admin,
        )
    )
    return len(page["items"])


def _keys(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        for key, inner in value.items():
            yield str(key)
            yield from _keys(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _keys(inner)


def _assert_no_referrer_detail(bodies: list[Any], secrets: list[str]) -> None:
    for body in bodies:
        text = json.dumps(body)
        for secret in secrets:
            assert secret not in text, f"a response contains {secret!r}"
        for key in _keys(body):
            lowered = key.lower()
            assert "referrer" not in lowered and lowered not in {
                "posted_by",
                "application_link",
                "owner",
            }, f"a response has the field {key!r}"


def test_request_referral_flow(stack: Stack, admin: dict[str, str]) -> None:
    job_id, referrer_id, referrer_email = _referral_job(stack, admin)
    secrets = [REFERRER_NAME, REFERRAL_LINK, "flow-b-referral-link", referrer_id, referrer_email]
    seen: list[Any] = []

    # A Visitor: no Authorization header at all, and no cookie comes back.
    board = stack.job.get("/public/jobs", params={"limit": 100})
    seen.append(_ok(board))
    page = stack.job.get(f"/public/jobs/{job_id}")
    public = _ok(page)
    seen.append(public)
    assert public["title"] == JOB_TITLE and public["referral_available"] is True
    assert "set-cookie" not in page.headers

    # Asking for a referral without a session is refused and creates nothing.
    anonymous = stack.application.post(
        "/candidate/referral-requests",
        json={"job_id": job_id, "consent_acknowledgement": True},
    )
    assert anonymous.status_code == 401, anonymous.text

    # An Unapproved_Candidate signs in and is refused, with nothing created (9.6).
    unapproved_id, unapproved = _unapproved_candidate(stack, admin)
    refused = stack.application.post(
        "/candidate/referral-requests",
        json={"job_id": job_id, "consent_acknowledgement": True},
        headers=unapproved,
    )
    assert refused.status_code == 403, refused.text
    seen.append(refused.json())
    assert _requests_for(stack, admin, job_id, unapproved_id) == 0
    assert stack.application.get(
        f"/candidate/referral-requests/by-job/{job_id}", headers=unapproved
    ).status_code in (403, 404)

    # An Approved_Candidate signs in; nothing exists until they confirm (8.2).
    approved_id, approved = _approved_candidate(stack, admin)
    before = stack.application.get(
        f"/candidate/referral-requests/by-job/{job_id}", headers=approved
    )
    assert before.status_code == 404, before.text
    assert _requests_for(stack, admin, job_id, approved_id) == 0

    # Confirming creates exactly one request with the status shown (8.3).
    created = _ok(
        stack.application.post(
            "/candidate/referral-requests",
            json={"job_id": job_id, "consent_acknowledgement": True},
            headers=approved,
        ),
        201,
    )
    seen.append(created)
    assert created["status"] == "Requested" and created["job_id"] == job_id
    assert _requests_for(stack, admin, job_id, approved_id) == 1
    assert _requests_for(stack, admin, job_id, unapproved_id) == 0

    # Every Candidate-facing read of the request, then the public job again (8.5, 7.6).
    seen.append(
        _ok(
            stack.application.get(f"/candidate/referral-requests/{created['id']}", headers=approved)
        )
    )
    seen.append(
        _ok(
            stack.application.get(f"/candidate/referral-requests/by-job/{job_id}", headers=approved)
        )
    )
    seen.append(_ok(stack.application.get("/candidate/referral-requests", headers=approved)))
    seen.append(
        _ok(
            stack.application.get(
                f"/candidate/referral-requests/{created['id']}/history", headers=approved
            )
        )
    )
    seen.append(_ok(stack.job.get(f"/public/jobs/{job_id}")))
    _assert_no_referrer_detail(seen, secrets)
