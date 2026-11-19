"""Threads end to end on the local stack (threads Requirements 25.1, 25.6, 25.7).

Run from any service virtualenv, e.g. ``cd backend/services/job-service && uv run
pytest ../../tests/e2e/threads``; see README.md. Skipped without a local stack.
"""

import uuid
from datetime import date, timedelta

import pytest
from conftest import Stack

pytestmark = pytest.mark.e2e

BODY = "E2E body text that must never be emailed"


def _candidate(stack: Stack, admin: dict[str, str]) -> tuple[str, str, dict[str, str], str]:
    account_id, address = stack.create_account(admin, "Candidate")
    session = stack.login(address)
    registered = stack.candidate.post(
        "/candidates",
        json={
            "full_name": "Dana E2E",
            "contact_email": address,
            "phone_number": "+972500000000",
            "location": "Haifa",
            "years_experience": 3,
        },
        headers=session,
    )
    registered.raise_for_status()
    return account_id, address, session, registered.json()["id"]


def test_candidate_and_hl_flow(stack: Stack, admin: dict[str, str]) -> None:
    """25.6: HL starts a thread; the Candidate gets one Immediate_Notification in their
    Recipient_Locale with the Thread_Link and no body; the Candidate replies; the reply
    is on the Candidate's own timeline with no actor id and in the HL view as Candidate."""
    account_id, address, session, record_id = _candidate(stack, admin)

    started = stack.candidate.post(
        f"/admin/candidates/{record_id}/threads",
        json={"subject": "Your one-on-one", "body": BODY, "post_key": "e2e-start"},
        headers=admin,
    )
    assert started.status_code == 201, started.text
    thread_id = started.json()["thread"]["id"]

    (notification,) = stack.smtp.to(address)
    assert notification.locale == stack.contact(account_id)["preferred_locale"]
    assert f"{stack.frontend}/candidate/threads/{thread_id}" in notification.body
    assert "Your one-on-one" in notification.body
    assert BODY not in notification.body

    reply = stack.candidate.post(
        f"/candidates/me/threads/{thread_id}/messages",
        json={"body": "Thanks, see you then", "post_key": "e2e-reply"},
        headers=session,
    )
    assert reply.status_code == 201, reply.text

    own_file = stack.candidate.get("/candidates/me/file", headers=session)
    assert own_file.status_code == 200
    posted = [e for e in own_file.json()["timeline"] if e["event_type"] == "Thread_Message_Posted"]
    assert len(posted) == 1
    assert posted[0]["thread_id"] == thread_id and posted[0]["author_label"] == "Candidate"
    assert "actor_id" not in posted[0]

    view = stack.candidate.get(f"/admin/candidates/{record_id}/threads/{thread_id}", headers=admin)
    assert view.status_code == 200
    labels = [(m["author_label"], m["body"]) for m in view.json()["messages"]]
    assert labels[-1] == ("Candidate", "Thanks, see you then")


def test_referrer_and_hl_flow(stack: Stack, admin: dict[str, str]) -> None:
    """25.7: an Approved Referrer starts a thread on their job; every Active HL_Admin is
    notified; HL replies; the Referrer is notified; every Referrer_Thread operation
    through a Candidate session is forbidden and returns no thread data."""
    referrer_id, referrer_address = stack.create_account(admin, "Referrer")
    referrer = stack.login(referrer_address)
    profile = stack.identity.post(
        "/referrers/me/profile",
        json={"full_name": "Rami E2E", "company_name": "Acme", "job_title": "Staff Engineer"},
        headers=referrer,
    )
    assert profile.status_code in (200, 201), profile.text
    approved = stack.identity.post(f"/admin/referrers/{referrer_id}/approve", headers=admin)
    assert approved.status_code == 200, approved.text

    job = stack.job.post(
        "/referrer/jobs",
        json={
            "title": "Backend Engineer",
            "company_name": "Acme",
            "location": "Haifa",
            "employment_type": "Full_Time",
            "seniority": "Mid",
            "description": "Build services.",
            "application_link": "https://acme.example/jobs/e2e",
            "expiry_date": (date.today() + timedelta(days=30)).isoformat(),
        },
        headers=referrer,
    )
    assert job.status_code == 201, job.text
    job_id = job.json()["id"]

    admins = {r["email"] for r in stack.hl_recipients()}
    assert admins
    started = stack.job.post(
        f"/referrer/jobs/{job_id}/threads",
        json={"subject": f"Referral {uuid.uuid4().hex[:6]}", "body": BODY, "post_key": "r1"},
        headers=referrer,
    )
    assert started.status_code == 201, started.text
    thread_id = started.json()["thread"]["id"]
    for address in admins:
        to_admin = [
            e for e in stack.smtp.to(address) if f"/admin/referrer-threads/{thread_id}" in e.body
        ]
        assert len(to_admin) == 1, address
        assert BODY not in to_admin[0].body

    reply = stack.job.post(
        f"/admin/referrer-threads/{thread_id}/messages",
        json={"body": "Thanks, we will look", "post_key": "h1"},
        headers=admin,
    )
    assert reply.status_code == 201, reply.text
    (to_referrer,) = stack.smtp.to(referrer_address)
    assert f"{stack.frontend}/referrer/threads/{thread_id}" in to_referrer.body
    assert "Thanks, we will look" not in to_referrer.body

    _, _, candidate, _ = _candidate(stack, admin)
    attempts = [
        ("GET", "/referrer/threads"),
        ("POST", "/referrer/threads"),
        ("GET", f"/referrer/jobs/{job_id}/threads"),
        ("POST", f"/referrer/jobs/{job_id}/threads"),
        ("GET", f"/referrer/threads/{thread_id}"),
        ("POST", f"/referrer/threads/{thread_id}/messages"),
        ("GET", f"/admin/referrer-threads/{thread_id}"),
        ("GET", f"/admin/referrer-threads/{thread_id}/events"),
        ("POST", f"/admin/referrer-threads/{thread_id}/messages"),
    ]
    for method, url in attempts:
        response = stack.job.request(
            method, url, json={"body": "x", "subject": "s", "post_key": "c"}, headers=candidate
        )
        assert response.status_code == 403, (method, url)
        assert thread_id not in response.text and "Referral" not in response.text
