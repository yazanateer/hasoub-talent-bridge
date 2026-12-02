"""A Worker replaced by ECS loses no queued work (infra-baseline 5.2; requirement 8.2).

The ai-matching Worker is stopped, a CV is uploaded while it is gone, and the parse has to
finish once ECS has started a replacement: the queue (SQS) held the message, and nothing
else consumed it. This needs AWS access (``CLOUD_AWS_REGION``, and your own credentials with
``ecs:ListTasks``, ``ecs:DescribeTasks`` and ``ecs:StopTask``); it is skipped without it, and
it never runs locally, where there is no separate Worker.

It stops the Environment's real Worker task: run it when that is acceptable. The Worker is
replaced by ECS within a minute or two.
"""

import os

import httpx
import pytest
from awskit import Aws, running_tasks, stop_tasks, wait_stopped
from cloudkit import body, ensure_account, expect, login, make_docx, poll
from conftest import CandidateRun, RunState, Target

pytestmark = pytest.mark.cloud

PARSE_TIMEOUT = float(os.getenv("CLOUD_PARSE_TIMEOUT_SECONDS", "300"))
REPLACE_TIMEOUT = float(os.getenv("CLOUD_REPLACE_TIMEOUT_SECONDS", "420"))
INTERVAL = float(os.getenv("CLOUD_POLL_INTERVAL_SECONDS", "5"))
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _version(response: httpx.Response, version_id: str) -> dict[str, object]:
    document = body(response, "candidate-service GET /candidates/me/cv")
    versions = document.get("versions")
    if isinstance(versions, list):
        for version in versions:
            if isinstance(version, dict) and version.get("id") == version_id:
                return version
    return {}


def test_a_parse_queued_while_the_worker_is_down_finishes_after_ecs_replaces_it(
    target: Target, run_id: str, run_state: RunState, aws: Aws | None
) -> None:
    if target.where != "cloud":
        pytest.skip("the Worker is a separate ECS service: only an Environment has one")
    if aws is None:
        pytest.skip("stopping the Worker needs AWS access: set CLOUD_AWS_REGION")
    stack = target.stack
    ecs = aws.ecs()

    # A Candidate of its own, so this check does not depend on the first flows.
    address = f"cloudcheck.{run_id}.restart@example.org"
    password = f"Cc-{run_id}-Zx9!kQ2m"
    admin = login(
        stack.identity, target.admin_email, target.admin_password, "the existing HL_Admin"
    )
    run_state.accounts[address] = ensure_account(
        stack.identity, admin, address, password, "Candidate"
    )
    session = login(stack.identity, address, password, "the restart check's Candidate")
    registered = expect(
        stack.candidate.post(
            "/candidates",
            json={
                "full_name": f"Samir Cloudcheck {run_id}",
                "contact_email": address,
                "phone_number": "+972500000002",
                "location": "Nazareth",
                "years_experience": 3,
                "summary": f"Invented profile of a cloud check. {run_state.marker}",
            },
            headers=session,
        ),
        201,
        "candidate-service POST /candidates",
    )

    before = running_tasks(ecs, aws.cluster, aws.worker_service)
    assert before, (
        f"ecs: no running task in {aws.worker_service}, local runs the Worker with the Service; "
        "there is nothing to stop"
    )
    stop_tasks(ecs, aws.cluster, before, "cloudcheck: a Worker restart with a parse queued")
    wait_stopped(ecs, aws.cluster, before, timeout=180, interval=INTERVAL)

    uploaded = stack.candidate.post(
        "/candidates/me/cv",
        files={
            "file": (
                "cloudcheck-restart.docx",
                make_docx(
                    [
                        f"Samir Cloudcheck {run_id}",
                        address,
                        "+972500000002",
                        "Skills",
                        "Python, SQL, Git",
                        "Experience",
                        f"Backend engineer, Cloudcheck Example Ltd (2023-2026). {run_state.marker}",
                    ]
                ),
                DOCX,
            )
        },
        headers=session,
    )
    expect(uploaded, 201, "candidate-service POST /candidates/me/cv with the Worker down")
    version_id = str(body(uploaded, "candidate-service POST /candidates/me/cv")["id"])
    run_state.candidates.append(
        CandidateRun(
            email=address,
            password=password,
            name=f"Samir Cloudcheck {run_id}",
            record_id=str(body(registered, "candidate-service POST /candidates")["id"]),
            version_id=version_id,
        )
    )

    def read() -> dict[str, object]:
        return _version(stack.candidate.get("/candidates/me/cv", headers=session), version_id)

    # The Worker is gone: the parse is waiting in the queue, not done.
    assert read().get("parse_status") in ("Uploaded", "Parsing"), (
        "ai-matching-service: the CV was parsed with the Worker stopped, so something other than "
        "the Worker consumes the queue; local has no second consumer"
    )

    replaced = poll(
        lambda: running_tasks(ecs, aws.cluster, aws.worker_service) - before,
        lambda fresh: bool(fresh),
        timeout=REPLACE_TIMEOUT,
        interval=INTERVAL,
        interface=f"ecs: {aws.worker_service}",
        waiting_for="a replacement task running",
        describe=lambda fresh: f"{len(fresh)} new running tasks",
    )
    finished = poll(
        read,
        lambda v: v.get("parse_status") in ("Parsed", "Failed"),
        timeout=PARSE_TIMEOUT + REPLACE_TIMEOUT,
        interval=INTERVAL,
        interface="ai-matching-service: the parse queued while the Worker was down",
        waiting_for="the CV version reaching Parsed after the replacement started",
        describe=lambda v: f"parse_status {v.get('parse_status')!r}",
    )
    assert finished.get("parse_status") == "Parsed", (
        "ai-matching-service: the parse queued while the Worker was down ended Failed, local "
        f"returns Parsed (replacement task: {sorted(replaced)})"
    )
    assert running_tasks(ecs, aws.cluster, aws.worker_service) - before, (
        "ecs: the replacement Worker task is no longer running after the parse"
    )
