"""``python -m demo seed``: create the Demo_Dataset through public contracts (12.4-12.8).

Every step is ``ensure_*``: look up first, create only what is absent, and move
a lifecycle forward only from its current state, so a second run changes
nothing (12.14) and a run that stopped half-way is completed by the next one.
The first HL_Admin comes from identity-service's own ``seed-admin`` command.
"""

import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

from demo.client import Headers, Services, StepFailed, bearer, expect
from demo.config import SERVICES_DIR, DemoConfig, service_env
from demo.cv import build_cv
from demo.dataset import (
    ACTIVE,
    ADMIN_EMAIL,
    CANDIDATES,
    COURSE_LINKS,
    DECLINE_MESSAGE,
    HL_JOB_SKILLS,
    HL_JOB_TITLE,
    REFERRAL_JOB_SKILLS,
    REFERRAL_JOB_TITLE,
    REFERRERS,
    STRONG,
    THREAD_SUBJECT,
    DemoCandidate,
)

Sleep = Callable[[float], None]


@dataclass
class Report:
    lines: list[str] = field(default_factory=list)
    created: int = 0

    def note(self, line: str, created: bool = False) -> None:
        self.lines.append(line)
        if created:
            self.created += 1


# --- accounts --------------------------------------------------------------------


def login(services: Services, email: str, password: str) -> Headers | None:
    response = services.identity.post("/auth/login", json={"email": email, "password": password})
    if response.status_code != 200:
        return None
    return bearer(str(response.json()["access_token"]))


def run_seed_admin(config: DemoConfig) -> None:
    """identity-service's own command creates the first HL_Admin (idempotent)."""
    env_overrides = {"SEED_ADMIN_EMAIL": ADMIN_EMAIL, "SEED_ADMIN_PASSWORD": config.password}
    result = subprocess.run(
        ["uv", "run", "python", "-m", "app.cli", "seed-admin"],
        cwd=SERVICES_DIR / "identity-service",
        env={**service_env("identity-service"), **env_overrides},
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise StepFailed(
            "identity-service seed-admin failed: run `uv run alembic upgrade head` in "
            f"backend/services/identity-service, then retry.\n{result.stderr[-800:]}"
        )


def ensure_admin(services: Services, config: DemoConfig, report: Report) -> Headers:
    admin = login(services, ADMIN_EMAIL, config.password)
    if admin is None:
        run_seed_admin(config)
        admin = login(services, ADMIN_EMAIL, config.password)
        if admin is None:
            raise StepFailed(
                f"cannot sign in as {ADMIN_EMAIL}: identity-service's SEED_ADMIN_PASSWORD "
                "must equal DEMO_PASSWORD (backend/demo/.env)."
            )
        report.note(f"HL_Admin {ADMIN_EMAIL}: created", created=True)
    else:
        report.note(f"HL_Admin {ADMIN_EMAIL}: present")
    return admin


def ensure_account(
    services: Services, admin: Headers, email: str, role: str, password: str, report: Report
) -> str:
    found = expect(
        services.identity.get("/accounts", params={"email": email}, headers=admin),
        f"look up account {email}",
    )
    if found:
        return str(found[0]["id"])
    created = expect(
        services.identity.post(
            "/accounts", json={"email": email, "password": password, "role": role}, headers=admin
        ),
        f"create {role} account {email}",
        201,
    )
    report.note(f"{role} {email}: account created", created=True)
    return str(created["id"])


# --- referrers -------------------------------------------------------------------


def ensure_referrers(
    services: Services, admin: Headers, config: DemoConfig, report: Report
) -> Headers:
    """Both Referrers with profiles; the first approved. Returns the approved one's session."""
    approved_session: Headers | None = None
    for referrer in REFERRERS:
        account_id = ensure_account(
            services, admin, referrer.email, "Referrer", config.password, report
        )
        session = login(services, referrer.email, config.password)
        if session is None:
            raise StepFailed(f"cannot sign in as {referrer.email}")
        profile = services.identity.get("/referrers/me/profile", headers=session)
        if profile.status_code == 404:
            profile = services.identity.post(
                "/referrers/me/profile",
                json={
                    "full_name": referrer.full_name,
                    "company_name": referrer.company,
                    "job_title": referrer.job_title,
                },
                headers=session,
            )
            expect(profile, f"submit referrer profile {referrer.email}", 201)
            report.note(f"Referrer {referrer.email}: profile submitted", created=True)
        state = expect(profile, f"read referrer profile {referrer.email}", 200, 201)[
            "approval_state"
        ]
        if referrer.approved and state == "Pending_Approval":
            expect(
                services.identity.post(f"/admin/referrers/{account_id}/approve", headers=admin),
                f"approve referrer {referrer.email}",
            )
            report.note(f"Referrer {referrer.email}: approved", created=True)
        if referrer.approved:
            approved_session = session
    assert approved_session is not None
    return approved_session


# --- candidates ------------------------------------------------------------------


@dataclass
class SeededCandidate:
    spec: DemoCandidate
    session: Headers
    record_id: str


def ensure_candidate_record(
    services: Services, admin: Headers, spec: DemoCandidate, config: DemoConfig, report: Report
) -> SeededCandidate:
    ensure_account(services, admin, spec.email, "Candidate", config.password, report)
    session = login(services, spec.email, config.password)
    if session is None:
        raise StepFailed(f"cannot sign in as {spec.email}")
    own = services.candidate.get("/candidates/me", headers=session)
    if own.status_code == 404:
        own = services.candidate.post(
            "/candidates",
            json={
                "full_name": spec.full_name,
                "contact_email": spec.email,
                "phone_number": "+972500000000",
                "location": spec.location,
                "years_experience": spec.years,
                "desired_title": spec.title,
                "key_skills": ["Python", "SQL", "Git"],
                "preferred_languages": ["Arabic", "Hebrew", "English"],
                **({"summary": spec.summary} if spec.summary else {}),
            },
            headers=session,
        )
        expect(own, f"register candidate {spec.email}", 201)
        report.note(f"Candidate {spec.email}: registered", created=True)
    record = expect(own, f"read candidate record {spec.email}", 200, 201)
    return SeededCandidate(spec, session, str(record["id"]))


def _state(services: Services, admin: Headers, record_id: str) -> str:
    record = expect(
        services.candidate.get(f"/admin/candidates/{record_id}", headers=admin),
        "read candidate state",
    )
    return str(record["lifecycle_state"])


def _schedule(services: Services, admin: Headers, candidate: SeededCandidate) -> None:
    """Propose two future slots (unless a request is open) and let the candidate pick one."""
    own = services.candidate.get("/candidates/me/scheduling-request", headers=candidate.session)
    request = own.json() if own.status_code == 200 else None
    if not request or request.get("status") != "Proposed":
        start = (datetime.now(UTC) + timedelta(days=3)).replace(
            hour=9, minute=0, second=0, microsecond=0
        )
        expect(
            services.candidate.post(
                f"/admin/candidates/{candidate.record_id}/scheduling-requests",
                json={
                    "slots": [
                        {"start": start.isoformat(), "duration_minutes": 45},
                        {"start": (start + timedelta(days=1)).isoformat(), "duration_minutes": 45},
                    ],
                    "format": {"kind": "video", "detail": "https://meet.example.org/demo"},
                },
                headers=admin,
            ),
            f"propose one-on-one slots for {candidate.spec.email}",
        )
        request = expect(
            services.candidate.get("/candidates/me/scheduling-request", headers=candidate.session),
            "read the proposed slots",
        )
    expect(
        services.candidate.post(
            f"/candidates/me/scheduling-requests/{request['id']}/select",
            json={"slot_id": request["slots"][0]["id"]},
            headers=candidate.session,
        ),
        f"select a one-on-one slot for {candidate.spec.email}",
    )


def ensure_state(
    services: Services, admin: Headers, candidate: SeededCandidate, report: Report
) -> None:
    """Move forward from the current Lifecycle_State to the target, one transition each."""
    target = candidate.spec.target
    rid = candidate.record_id
    for _ in range(5):
        state = _state(services, admin, rid)
        if state == target:
            return
        if state == "Registered":
            step = services.candidate.post(f"/admin/candidates/{rid}/review", headers=admin)
            expect(step, f"move {candidate.spec.email} to review")
        elif state == "Under_Review" and target == "Declined":
            step = services.candidate.post(
                f"/admin/candidates/{rid}/decline",
                json={"message": DECLINE_MESSAGE},
                headers=admin,
            )
            expect(step, f"decline {candidate.spec.email}")
        elif state == "Under_Review":
            _schedule(services, admin, candidate)
        elif state == "One_on_One_Scheduled" and target == "Approved_Active":
            step = services.candidate.post(f"/admin/candidates/{rid}/approve", headers=admin)
            expect(step, f"approve {candidate.spec.email}")
        else:
            raise StepFailed(
                f"{candidate.spec.email} is {state} and cannot reach {target}; run "
                "`python -m demo purge` and seed again."
            )
        report.note(f"Candidate {candidate.spec.email}: now {_state(services, admin, rid)}", True)
    raise StepFailed(f"{candidate.spec.email} did not reach {target}")


# --- CV, jobs, applications, thread, matches ---------------------------------------


def ensure_confirmed_cv(
    services: Services,
    candidate: SeededCandidate,
    wait_seconds: float,
    sleep: Sleep,
    report: Report,
) -> None:
    def current() -> dict[str, Any] | None:
        response = services.candidate.get("/candidates/me/cv", headers=candidate.session)
        if response.status_code == 404:
            return None
        document = expect(response, "read the demo CV")
        versions = [v for v in document.get("versions", []) if v.get("is_current")]
        return versions[0] if versions else None

    version = current()
    if version is None or version["parse_status"] == "Failed":
        expect(
            services.candidate.post(
                "/candidates/me/cv",
                files={
                    "file": (
                        "demo-cv.docx",
                        build_cv(candidate.spec),
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    )
                },
                headers=candidate.session,
            ),
            "upload the demo CV",
            200,
            201,
            202,
        )
        report.note(f"Candidate {candidate.spec.email}: CV uploaded", created=True)
    deadline = time.monotonic() + wait_seconds
    while True:
        version = current()
        if version and version["parse_status"] in ("Parsed", "Confirmed"):
            break
        if time.monotonic() > deadline:
            raise StepFailed(
                "the demo CV was not parsed within the wait: check that ai-matching-service "
                "runs (MODEL_CLIENT_KIND=stub) and candidate-service can reach it."
            )
        sleep(2)
    if version["parse_status"] == "Parsed":
        expect(
            services.candidate.post(
                f"/candidates/me/cv/versions/{version['id']}/confirm",
                json={"corrections": {}},
                headers=candidate.session,
            ),
            "confirm the demo CV",
        )
        report.note(f"Candidate {candidate.spec.email}: CV confirmed", created=True)


def _job_body(
    title: str, link: str, skills: tuple[tuple[str, ...], tuple[str, ...]]
) -> dict[str, Any]:
    required, nice = skills
    return {
        "title": title,
        "company_name": "Example Cloud Ltd",
        "location": "Haifa",
        "is_remote": False,
        "employment_type": "Full_Time",
        "seniority": "Mid",
        "description": (
            "Build and run Python services with FastAPI and PostgreSQL. You will design "
            "REST APIs, own database schemas and improve CI."
        ),
        "required_skills": list(required),
        "nice_to_have_skills": list(nice),
        "application_link": link,
        "expiry_date": (date.today() + timedelta(days=60)).isoformat(),
    }


def ensure_jobs(
    services: Services, admin: Headers, referrer: Headers, report: Report
) -> tuple[str, str]:
    listing = expect(
        services.job.get("/admin/jobs", params={"q": HL_JOB_TITLE}, headers=admin),
        "look up the demo HL job",
    )
    hl = next((j for j in listing["items"] if j["title"] == HL_JOB_TITLE), None)
    if hl is None:
        hl = expect(
            services.job.post(
                "/admin/jobs",
                json=_job_body(
                    HL_JOB_TITLE, "https://careers.example.org/jobs/backend-demo", HL_JOB_SKILLS
                ),
                headers=admin,
            ),
            "post the demo HL job",
            201,
        )
        report.note(f"Job '{HL_JOB_TITLE}': posted by HL", created=True)
    own = expect(services.job.get("/referrer/jobs", headers=referrer), "list referral jobs")
    referral = next((j for j in own["items"] if j["title"] == REFERRAL_JOB_TITLE), None)
    if referral is None:
        referral = expect(
            services.job.post(
                "/referrer/jobs",
                json=_job_body(
                    REFERRAL_JOB_TITLE,
                    "https://careers.example.org/jobs/platform-demo",
                    REFERRAL_JOB_SKILLS,
                ),
                headers=referrer,
            ),
            "post the demo referral job",
            201,
        )
        report.note(f"Job '{REFERRAL_JOB_TITLE}': posted by the approved Referrer", created=True)
    return str(hl["id"]), str(referral["id"])


def ensure_application(
    services: Services, candidate: SeededCandidate, job_id: str, status: str, report: Report
) -> None:
    found = services.application.get(
        f"/candidate/applications/by-job/{job_id}", headers=candidate.session
    )
    if found.status_code == 404:
        expect(
            services.application.post(
                "/candidate/applications", json={"job_id": job_id}, headers=candidate.session
            ),
            "record an application (Interested)",
            200,
            201,
        )
        report.note(f"Application on job {job_id}: Interested", created=True)
        found = services.application.get(
            f"/candidate/applications/by-job/{job_id}", headers=candidate.session
        )
    application = expect(found, "read the application")
    if status != application["status"] and application["status"] == "Interested":
        expect(
            services.application.post(
                f"/candidate/applications/{application['id']}/status",
                json={"status": status},
                headers=candidate.session,
            ),
            f"report the application as {status}",
        )
        report.note(f"Application on job {job_id}: {status}", created=True)


def ensure_thread(
    services: Services, admin: Headers, candidate: SeededCandidate, report: Report
) -> None:
    base = f"/admin/candidates/{candidate.record_id}/threads"
    page = expect(services.candidate.get(base, headers=admin), "list the candidate's threads")
    thread = next((t for t in page["items"] if t["subject"] == THREAD_SUBJECT), None)
    if thread is None:
        started = expect(
            services.candidate.post(
                base,
                json={
                    "subject": THREAD_SUBJECT,
                    "body": "Hi! This is where HL and you talk. Your one-on-one notes and "
                    "next steps will come here.",
                    "post_key": "demo-thread-start",
                },
                headers=admin,
            ),
            "start the demo thread",
            200,
            201,
        )
        thread = started["thread"]
        report.note(f"Thread '{THREAD_SUBJECT}': started by HL", created=True)
    # post_key makes the reply idempotent: a repeat returns the stored message.
    expect(
        services.candidate.post(
            f"/candidates/me/threads/{thread['id']}/messages",
            json={"body": "Thank you! Looking forward to it.", "post_key": "demo-reply-1"},
            headers=candidate.session,
        ),
        "post the candidate's reply",
        200,
        201,
    )


def ensure_matches(
    services: Services,
    admin: Headers,
    candidate: SeededCandidate,
    job_id: str,
    wait_seconds: float,
    sleep: Sleep,
    report: Report,
) -> None:
    def matches() -> list[Any]:
        response = services.ai.get("/matches/me", params={"lang": "en"}, headers=candidate.session)
        body = response.json() if response.status_code == 200 else []
        return body if isinstance(body, list) else []

    for attempt in range(2):
        deadline = time.monotonic() + wait_seconds
        while time.monotonic() < deadline:
            found = matches()
            if found:
                report.note(f"Matches for {candidate.spec.email}: {len(found)}")
                return
            sleep(3)
        if attempt == 0:
            services.ai.post(f"/admin/jobs/{job_id}/ranking/recompute", headers=admin)
    raise StepFailed(
        "no match appeared for the demo candidate: check ai-matching-service "
        "(JOB_SOURCE_KIND=http, EMBEDDING_CLIENT_KIND=local) and its logs."
    )


def ensure_course_links(services: Services, admin: Headers, report: Report) -> None:
    """Two example Course_Links (skill-gap-insights 6.1), each created once."""
    existing = expect(
        services.ai.get("/admin/insights/course-links", headers=admin), "list course links"
    )
    present = {(link["skill"], link["title"]) for link in existing}
    for link in COURSE_LINKS:
        if (link.skill, link.title) in present:
            continue
        expect(
            services.ai.post(
                "/admin/insights/course-links",
                json={"skill": link.skill, "title": link.title, "url": link.url},
                headers=admin,
            ),
            f"add the demo course link for {link.skill}",
            201,
        )
        report.note(f"Course link '{link.title}' for {link.skill}", created=True)


def ensure_community_insights(
    services: Services,
    admin: Headers,
    job_id: str,
    wait_seconds: float,
    sleep: Sleep,
    report: Report,
) -> None:
    """Wait for a Community_Insights refresh to have run (skill-gap-insights 6.1).

    The match worker schedules one INSIGHTS_REFRESH after the match tasks the
    seed caused, and the reconciler schedules one on every pass; there is no
    public route that runs one. If none has run within the wait, a ranking
    recompute schedules match tasks again, and with them a refresh.
    """

    def computed() -> dict[str, Any] | None:
        response = services.ai.get("/admin/insights/skills", params={"lang": "en"}, headers=admin)
        body = response.json() if response.status_code == 200 else {}
        if isinstance(body, dict) and body.get("computed_at") and body.get("skills"):
            return body
        return None

    for attempt in range(2):
        deadline = time.monotonic() + wait_seconds
        while time.monotonic() < deadline:
            found = computed()
            if found:
                report.note(
                    f"Community insights: {len(found['skills'])} skills, "
                    f"{found['open_jobs']} open jobs, {found['eligible_candidates']} candidates"
                )
                return
            sleep(3)
        if attempt == 0:
            services.ai.post(f"/admin/jobs/{job_id}/ranking/recompute", headers=admin)
    raise StepFailed(
        "community insights were not computed: check that ai-matching-service's match "
        "worker is running (MATCH_QUEUE_KIND) and its logs."
    )


def seed(
    services: Services,
    config: DemoConfig,
    sleep: Sleep = time.sleep,
    report: Report | None = None,
) -> Report:
    report = report or Report()
    admin = ensure_admin(services, config, report)
    referrer = ensure_referrers(services, admin, config, report)
    seeded = [ensure_candidate_record(services, admin, c, config, report) for c in CANDIDATES]
    active = next(c for c in seeded if c.spec == ACTIVE)
    strong = next(c for c in seeded if c.spec == STRONG)
    ensure_confirmed_cv(services, active, config.wait_seconds, sleep, report)
    ensure_confirmed_cv(services, strong, config.wait_seconds, sleep, report)
    for candidate in seeded:
        ensure_state(services, admin, candidate, report)
    hl_job, referral_job = ensure_jobs(services, admin, referrer, report)
    ensure_application(services, active, hl_job, "Interested", report)
    ensure_application(services, active, referral_job, "Submitted", report)
    ensure_thread(services, admin, active, report)
    ensure_matches(services, admin, active, hl_job, config.wait_seconds, sleep, report)
    ensure_matches(services, admin, strong, hl_job, config.wait_seconds, sleep, report)
    ensure_course_links(services, admin, report)
    ensure_community_insights(services, admin, referral_job, config.wait_seconds, sleep, report)
    return report
