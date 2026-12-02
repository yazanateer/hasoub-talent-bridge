"""The first flows of the Integration_Checks (infra-baseline 5.1; requirements 8.1 to 8.4).

One suite, in order, each flow building on the one before (design: Integration_Checks):

  1. sign in as an HL_Admin, a Candidate and a Referrer, on accounts made for this run;
  2. upload a CV and download it again through its link;
  3. wait for the background parse and confirm it;
  4. post a job, wait for the score, and read it as the Candidate and as the HL_Admin.

A flow whose earlier flow failed is skipped, not failed again. Every failure names the
interface and the difference from the local implementation (8.3). Email, a Worker restart
and the edge are 5.2; erasure, leaks and cleanup are 5.3, so for now the run's accounts
stay in the Environment.
"""

import os
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from cloudkit import body, expect, login, make_docx, poll
from conftest import CandidateRun, RunState, Target

pytestmark = pytest.mark.cloud

PARSE_TIMEOUT = float(os.getenv("CLOUD_PARSE_TIMEOUT_SECONDS", "300"))
# A new job reaches ai-matching through its reconciler, every few minutes (design: Service
# runtime), and the score follows: the wait has to cover that.
SCORE_TIMEOUT = float(os.getenv("CLOUD_SCORE_TIMEOUT_SECONDS", "900"))
INTERVAL = float(os.getenv("CLOUD_POLL_INTERVAL_SECONDS", "5"))
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
ROLES = ("HL_Admin", "Candidate", "Referrer")
BANDS = {"Recommended", "Possible_Fit", "Stretch"}


@dataclass
class Flow:
    """What one flow hands to the next."""

    run_id: str
    password: str
    done: set[str] = field(default_factory=set)
    emails: dict[str, str] = field(default_factory=dict)
    accounts: dict[str, str] = field(default_factory=dict)
    sessions: dict[str, dict[str, str]] = field(default_factory=dict)
    cv_bytes: bytes = b""
    version_id: str = ""
    record_id: str = ""
    job_id: str = ""

    def need(self, step: str) -> None:
        if step not in self.done:
            pytest.skip(f"skipped: the flow '{step}' did not pass")


@pytest.fixture(scope="module")
def flow(run_id: str) -> Flow:
    # Long enough and mixed for the local rule (12 characters) and the Cognito pool's.
    return Flow(run_id=run_id, password=f"Cc-{run_id}-Zx9!kQ2m")


def _login(target: Target, email: str, password: str, who: str) -> dict[str, str]:
    return login(target.stack.identity, email, password, who)


def _poll_cv(target: Target, flow: Flow) -> httpx.Response:
    return target.stack.candidate.get("/candidates/me/cv", headers=flow.sessions["Candidate"])


def _version(response: httpx.Response, version_id: str) -> dict[str, object]:
    document = body(response, "candidate-service GET /candidates/me/cv")
    versions = document.get("versions")
    assert isinstance(versions, list), "candidate-service GET /candidates/me/cv: no versions list"
    for version in versions:
        if isinstance(version, dict) and version.get("id") == version_id:
            return version
    return {}


# --- 1. sign in as each role ---------------------------------------------------------


def test_sign_in_as_each_role(target: Target, flow: Flow, run_state: RunState) -> None:
    stack = target.stack
    admin = _login(target, target.admin_email, target.admin_password, "the existing HL_Admin")
    for role in ROLES:
        email = f"cloudcheck.{flow.run_id}.{role.lower()}@example.org"
        created = stack.identity.post(
            "/accounts",
            json={"email": email, "password": flow.password, "role": role},
            headers=admin,
        )
        expect(created, 201, f"identity-service POST /accounts for a {role}")
        account = body(created, f"identity-service POST /accounts for a {role}")
        assert account.get("role") == role, (
            f"identity-service POST /accounts: the {role} account came back as "
            f"{account.get('role')!r}, local returns {role!r}"
        )
        assert account.get("account_state") == "Active", (
            f"identity-service POST /accounts: the {role} account is "
            f"{account.get('account_state')!r}, local returns 'Active'"
        )
        flow.emails[role] = email
        flow.accounts[role] = str(account["id"])
        run_state.accounts[email] = str(account["id"])

        session = _login(target, email, flow.password, f"the {role}")
        me = stack.identity.get("/auth/me", headers=session)
        expect(me, 200, f"identity-service GET /auth/me as the {role}")
        assert body(me, "identity-service GET /auth/me").get("role") == role, (
            f"identity-service GET /auth/me: the {role}'s session reads as another role, "
            f"local returns {role!r}"
        )
        flow.sessions[role] = session

    wrong = stack.identity.post(
        "/auth/login", json={"email": flow.emails["Candidate"], "password": flow.password + "x"}
    )
    expect(wrong, 401, "identity-service POST /auth/login with a wrong password")
    flow.done.add("sign in")


# --- 2. upload a CV and download it again -----------------------------------------------


def test_cv_upload_and_download_through_the_link(
    target: Target, flow: Flow, run_state: RunState
) -> None:
    flow.need("sign in")
    stack = target.stack
    candidate = flow.sessions["Candidate"]

    registered = stack.candidate.post(
        "/candidates",
        json={
            "full_name": f"Layla Cloudcheck {flow.run_id}",
            "contact_email": flow.emails["Candidate"],
            "phone_number": "+972500000001",
            "location": "Haifa",
            "years_experience": 5,
            "desired_title": "Backend Engineer",
            "key_skills": ["Python", "FastAPI", "PostgreSQL"],
            "preferred_languages": ["Arabic", "Hebrew", "English"],
            "summary": f"Invented profile of a cloud check. {run_state.marker}",
        },
        headers=candidate,
    )
    expect(registered, 201, "candidate-service POST /candidates")
    record = body(registered, "candidate-service POST /candidates")
    assert record.get("lifecycle_state") == "Registered", (
        f"candidate-service POST /candidates: the record starts as "
        f"{record.get('lifecycle_state')!r}, "
        "local returns 'Registered'"
    )
    flow.record_id = str(record["id"])

    flow.cv_bytes = make_docx(
        [
            f"Layla Cloudcheck {flow.run_id}",
            "Backend Engineer - Haifa",
            flow.emails["Candidate"],
            "+972500000001",
            "Summary",
            "Backend engineer with five years of experience building web services. "
            f"{run_state.marker}",
            "Skills",
            "Python, FastAPI, PostgreSQL, Docker, Git",
            "Experience",
            "Backend engineer, Cloudcheck Example Ltd (2021-2026): REST APIs in Python and "
            "FastAPI, "
            "PostgreSQL schemas, CI pipelines.",
            "Languages",
            "Arabic, Hebrew, English",
        ]
    )
    uploaded = stack.candidate.post(
        "/candidates/me/cv",
        files={"file": ("cloudcheck-cv.docx", flow.cv_bytes, DOCX)},
        headers=candidate,
    )
    expect(uploaded, 201, "candidate-service POST /candidates/me/cv (upload to the object store)")
    version = body(uploaded, "candidate-service POST /candidates/me/cv")
    assert version.get("parse_status") != "Failed", (
        "candidate-service POST /candidates/me/cv: the version was Failed at upload, "
        "local returns Parsing; ai-matching could not be reached"
    )
    flow.version_id = str(version["id"])
    run_state.candidates.append(
        CandidateRun(
            email=flow.emails["Candidate"],
            password=flow.password,
            name=f"Layla Cloudcheck {flow.run_id}",
            record_id=flow.record_id,
            version_id=flow.version_id,
        )
    )

    link = stack.candidate.get(
        f"/candidates/me/cv/versions/{flow.version_id}/file", headers=candidate
    )
    expect(
        link, 200, "candidate-service GET /candidates/me/cv/versions/{id}/file (the download link)"
    )
    access = body(link, "candidate-service GET .../file")
    url = access.get("url")
    assert isinstance(url, str) and url, "candidate-service GET .../file: no url"
    expires = access.get("expires_in_seconds")
    assert isinstance(expires, int) and expires > 0, (
        f"candidate-service GET .../file: expires_in_seconds is {expires!r}, local returns a "
        f"positive number"
    )

    # An absolute link (S3) is followed as it is, with no session; a relative one (the local
    # store) belongs to the candidate-service's public path.
    downloaded = httpx.get(url, timeout=30) if url.startswith("http") else stack.candidate.get(url)
    expect(
        downloaded, 200, "object store: download of the uploaded CV through its link", local="200"
    )
    assert downloaded.content == flow.cv_bytes, (
        f"object store: the downloaded CV has {len(downloaded.content)} bytes, the uploaded one "
        f"{len(flow.cv_bytes)}; local returns the file unchanged"
    )
    flow.done.add("cv upload")


# --- 3. the background parse, confirmed ------------------------------------------------------


def test_the_background_parse_finishes_and_is_confirmed(target: Target, flow: Flow) -> None:
    flow.need("cv upload")
    stack = target.stack
    candidate = flow.sessions["Candidate"]

    finished = poll(
        lambda: _version(_poll_cv(target, flow), flow.version_id),
        lambda v: v.get("parse_status") in ("Parsed", "Failed"),
        timeout=PARSE_TIMEOUT,
        interval=INTERVAL,
        interface="ai-matching-service: background parse of the uploaded CV",
        waiting_for="the CV version reaching Parsed",
        describe=lambda v: f"parse_status {v.get('parse_status')!r}",
    )
    assert finished.get("parse_status") == "Parsed", (
        "ai-matching-service: background parse of the uploaded CV ended Failed, local returns "
        "Parsed "
        "(the queue, the Worker, the model or the file fetch)"
    )

    extraction = stack.candidate.get(
        f"/candidates/me/cv/versions/{flow.version_id}/extraction", headers=candidate
    )
    expect(extraction, 200, "candidate-service GET .../extraction (read through ai-matching)")
    fields = body(extraction, "candidate-service GET .../extraction").get("fields")
    assert isinstance(fields, list) and fields, (
        "ai-matching-service: the extraction has no fields, local returns the CV's name, contact "
        "and skills"
    )

    confirmed = stack.candidate.post(
        f"/candidates/me/cv/versions/{flow.version_id}/confirm", headers=candidate
    )
    expect(confirmed, 200, "candidate-service POST .../confirm")
    result = body(confirmed, "candidate-service POST .../confirm")
    assert result.get("parse_status") == "Confirmed", (
        f"candidate-service POST .../confirm: the version is {result.get('parse_status')!r}, "
        "local returns 'Confirmed'"
    )
    document = body(_poll_cv(target, flow), "candidate-service GET /candidates/me/cv")
    assert document.get("current_facts"), (
        "candidate-service GET /candidates/me/cv: no current_facts after the confirm, "
        "local returns the confirmed facts"
    )
    flow.done.add("parse and confirm")


# --- 4. the score, read by the Candidate and by the HL_Admin -----------------------------------


def test_the_score_is_read_by_the_candidate_and_the_admin(
    target: Target, flow: Flow, run_state: RunState
) -> None:
    flow.need("parse and confirm")
    stack = target.stack
    admin = flow.sessions["HL_Admin"]
    candidate = flow.sessions["Candidate"]
    record = flow.record_id

    # No approval is needed for a score: a confirmed CV makes the Candidate eligible, and the
    # lifecycle states before Approved_Active may read their scores. Taking the Candidate through
    # the review and the one-on-one would email the account, and email is checked on its own (5.2).

    created = stack.job.post(
        "/admin/jobs",
        json={
            "title": f"Cloudcheck Backend Engineer {flow.run_id}",
            "company_name": "Cloudcheck Example Ltd",
            "location": "Haifa",
            "is_remote": False,
            "employment_type": "Full_Time",
            "seniority": "Mid",
            "description": (
                "Build Python services with FastAPI and PostgreSQL. "
                f"An invented job of a cloud check. {run_state.marker}"
            ),
            "required_skills": ["Python", "FastAPI", "PostgreSQL"],
            "nice_to_have_skills": ["Docker"],
            "application_link": "https://careers.example.org/cloudcheck",
            "expiry_date": (datetime.now(UTC) + timedelta(days=30)).date().isoformat(),
        },
        headers=admin,
    )
    expect(created, 201, "job-service POST /admin/jobs")
    flow.job_id = str(body(created, "job-service POST /admin/jobs")["id"])
    run_state.jobs.append(flow.job_id)

    started = time.monotonic()
    nudged = [0.0]

    def read_score() -> httpx.Response:
        # ai-matching finds a new job when its reconciler next runs; once it knows the job, a
        # recompute asks for the scores now instead of waiting for the next change.
        elapsed = time.monotonic() - started
        if elapsed > 60 and elapsed - nudged[0] > 120:
            nudged[0] = elapsed
            stack.ai_matching.post(f"/admin/jobs/{flow.job_id}/ranking/recompute", headers=admin)
        return stack.ai_matching.get(f"/matches/me/jobs/{flow.job_id}", headers=candidate)

    def scored(response: httpx.Response) -> bool:
        if response.status_code != 200:
            return False
        data = response.json()
        return isinstance(data, dict) and "score" in data

    answer = poll(
        read_score,
        scored,
        timeout=SCORE_TIMEOUT,
        interval=INTERVAL,
        interface="ai-matching-service: background score of the job for the Candidate",
        waiting_for="a score for the new job",
        describe=lambda r: f"{r.status_code} {r.text[:120]}",
    )
    mine = body(answer, "ai-matching-service GET /matches/me/jobs/{job_id}")
    score, band = mine.get("score"), mine.get("band")
    assert isinstance(score, int) and 0 <= score <= 100, (
        f"ai-matching-service GET /matches/me/jobs/{{job_id}}: score {score!r}, local returns an "
        f"integer 0 to 100"
    )
    assert band in BANDS, (
        f"ai-matching-service GET /matches/me/jobs/{{job_id}}: band {band!r}, local returns one "
        f"of {sorted(BANDS)}"
    )
    # What the Candidate may not see (product invariants 1 and 2, enforced server-side).
    explanation = mine.get("explanation")
    assert isinstance(explanation, dict) and "components" not in explanation, (
        "ai-matching-service GET /matches/me/jobs/{job_id}: the Candidate's score carries the "
        "admin's score components, local returns none"
    )
    assert "record_id" not in mine, (
        "ai-matching-service GET /matches/me/jobs/{job_id}: the Candidate's score names a record id"
    )

    def read_ranking() -> list[dict[str, object]]:
        response = expect(
            stack.ai_matching.get(f"/admin/jobs/{flow.job_id}/ranking", headers=admin),
            200,
            "ai-matching-service GET /admin/jobs/{job_id}/ranking",
        )
        data = response.json()
        assert isinstance(data, list), (
            "ai-matching-service GET /admin/jobs/{job_id}/ranking: not a list"
        )
        return [item for item in data if isinstance(item, dict)]

    ranking = poll(
        read_ranking,
        lambda items: any(item.get("record_id") == record for item in items),
        timeout=120,
        interval=INTERVAL,
        interface="ai-matching-service: the job's ranking for the HL_Admin",
        waiting_for="the Candidate in the ranking",
        describe=lambda items: f"{len(items)} candidates ranked",
    )
    theirs = next(item for item in ranking if item.get("record_id") == record)
    assert (theirs.get("score"), theirs.get("band")) == (score, band), (
        f"ai-matching-service: the HL_Admin reads {theirs.get('score')}/{theirs.get('band')} "
        f"where the "
        f"Candidate reads {score}/{band}; local returns the same result to both"
    )
    components = theirs.get("explanation", {})
    assert isinstance(components, dict) and components.get("components"), (
        "ai-matching-service GET /admin/jobs/{job_id}/ranking: the HL_Admin's score has no "
        "components, "
        "local returns them"
    )

    per_candidate = body_list(
        stack.ai_matching.get(f"/admin/candidates/{record}/matches", headers=admin),
        "ai-matching-service GET /admin/candidates/{id}/matches",
    )
    assert any(
        isinstance(item.get("job"), dict) and item["job"].get("job_id") == flow.job_id
        for item in per_candidate
    ), (
        "ai-matching-service GET /admin/candidates/{id}/matches: the new job is missing, local "
        "lists it"
    )
    flow.done.add("score")


def body_list(response: httpx.Response, interface: str) -> list[dict[str, object]]:
    expect(response, 200, interface)
    data = response.json()
    assert isinstance(data, list), f"{interface}: the body is not a list, local returns a list"
    return [item for item in data if isinstance(item, dict)]
