"""Referral requests end to end on the local stack (referral-requests 13.1, 13.10-13.12).

An approved Candidate requests a referral on a Referral_Job, an HL_Admin forwards it,
the Owning_Referrer marks it referred, the Candidate sees ``Referred``, and the HL
history has exactly three entries in ascending order. Black box: HTTP only.

Run from any service directory, e.g. ``cd backend/services/application-service &&
DATABASE_URL=1 uv run pytest ../../tests/e2e/referrals -m e2e``.
"""

from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from conftest import SERVICES, Stack

pytestmark = pytest.mark.e2e

# Each probe is short, so an unreachable service fails well within 60 seconds (13.12).
PROBE_TIMEOUT_SECONDS = 5


def _require_up(stack: Stack) -> None:
    for name in SERVICES:
        url = f"http://127.0.0.1:{stack.ports[name]}/health/live"
        try:
            ok = httpx.get(url, timeout=PROBE_TIMEOUT_SECONDS).status_code == 200
        except httpx.HTTPError:
            ok = False
        if not ok:
            pytest.fail(f"{name}-service is unreachable on the local stack")


def _ok(response: httpx.Response, *codes: int) -> dict[str, object]:
    assert response.status_code in (codes or (200,)), response.text
    body: dict[str, object] = response.json()
    return body


def _approved_candidate(stack: Stack, admin: dict[str, str]) -> tuple[str, dict[str, str]]:
    """A fresh Candidate taken Registered → Under_Review → One-on-one → Approved_Active."""
    account_id, address = stack.create_account(admin, "Candidate")
    session = stack.login(address)
    record = _ok(
        stack.candidate.post(
            "/candidates",
            json={
                "full_name": "Dana Referral",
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
    rid = record["id"]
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
    slots = request["slots"]
    assert isinstance(slots, list)
    _ok(
        stack.candidate.post(
            f"/candidates/me/scheduling-requests/{request['id']}/select",
            json={"slot_id": slots[0]["id"]},
            headers=session,
        ),
        200,
        201,
    )
    _ok(stack.candidate.post(f"/admin/candidates/{rid}/approve", headers=admin))
    state = _ok(stack.candidate.get(f"/admin/candidates/{rid}", headers=admin))
    assert state["lifecycle_state"] == "Approved_Active"
    return account_id, session


def _referral_job(stack: Stack, admin: dict[str, str]) -> tuple[str, str, dict[str, str]]:
    """An approved Referrer's open Referral_Job; returns (referrer id, job id, session)."""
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
                "title": "Platform Engineer",
                "company_name": "Acme",
                "location": "Haifa",
                "employment_type": "Full_Time",
                "seniority": "Mid",
                "description": "Build the platform.",
                "application_link": "https://acme.example/jobs/referral-e2e",
                "expiry_date": (date.today() + timedelta(days=30)).isoformat(),
            },
            headers=referrer,
        ),
        201,
    )
    return referrer_id, str(job["id"]), referrer


def test_request_forward_refer_and_history(stack: Stack, admin: dict[str, str]) -> None:
    _require_up(stack)
    _, candidate = _approved_candidate(stack, admin)
    referrer_id, job_id, referrer = _referral_job(stack, admin)

    created = _ok(
        stack.application.post(
            "/candidate/referral-requests",
            json={"job_id": job_id, "consent_acknowledgement": True},
            headers=candidate,
        ),
        201,
    )
    request_id = created["id"]
    assert created["status"] == "Requested"
    assert created["job_title"] == "Platform Engineer"

    # The Referrer sees nothing before HL forwards it.
    assert (
        stack.application.get(
            f"/referrer/referral-requests/{request_id}", headers=referrer
        ).status_code
        == 404
    )

    forwarded = _ok(
        stack.application.post(f"/admin/referral-requests/{request_id}/forward", headers=admin)
    )
    assert forwarded["status"] == "Sent_To_Referrer"
    assert forwarded["owning_referrer_account_id"] == referrer_id

    seen = _ok(stack.application.get(f"/referrer/referral-requests/{request_id}", headers=referrer))
    assert seen["candidate_full_name"] == "Dana Referral"
    referred = _ok(
        stack.application.post(
            f"/referrer/referral-requests/{request_id}/respond",
            json={"outcome": "Referred"},
            headers=referrer,
        )
    )
    assert referred["status"] == "Referred"

    own = _ok(
        stack.application.get(f"/candidate/referral-requests/{request_id}", headers=candidate)
    )
    assert own["status"] == "Referred"

    detail = _ok(stack.application.get(f"/admin/referral-requests/{request_id}", headers=admin))
    history = detail["history"]
    assert isinstance(history, list) and len(history) == 3
    assert [(h["from_status"], h["to_status"], h["actor_kind"]) for h in history] == [
        (None, "Requested", "Candidate"),
        ("Requested", "Sent_To_Referrer", "HL_Admin"),
        ("Sent_To_Referrer", "Referred", "Referrer"),
    ]
    stamps = [datetime.fromisoformat(h["created_at"]) for h in history]
    assert stamps == sorted(stamps)
    assert all(h["actor_account_id"] for h in history)
