"""Erasure, and what must not leak (infra-baseline 5.3; requirements 8.5, 7.4; NFR 1.3, 1.5).

These run last: they erase what the other checks made.

* **erased:** each Candidate of the run is erased through the product's own flow (the Candidate
  asks, an HL_Admin fulfils), and the rows, the CV and its stored object are gone, as far as
  the public API can show.
* **forgotten:** what ai-matching derived from them (matches, scores, the ranking) is gone
  too. The owner no longer returns the record, and ai-matching forgets what it computed from
  it in a full reconcile pass, which can be an hour away at the default interval. This check
  waits for it; deselect it with ``-m 'cloud and not slow'`` for a quick run.
* **no leak:** the invented values of the run (a marker in every profile, CV and job, the
  names and the addresses) appear in none of the Environment's log groups, and in no Sentry
  issue. Both need credentials (``CLOUD_AWS_REGION``; ``CLOUD_SENTRY_TOKEN`` and
  ``CLOUD_SENTRY_ORG``); each skips without them.

Afterwards the run's accounts are disabled and its jobs closed (conftest), so the suite can
run again.
"""

import os
import time

import httpx
import pytest
import sentrykit
from awskit import Aws, has_event, log_groups, search_logs
from cloudkit import body, expect, login, poll
from conftest import CandidateRun, RunState, Target

pytestmark = pytest.mark.cloud

FORGET_TIMEOUT = float(os.getenv("CLOUD_FORGET_TIMEOUT_SECONDS", "4500"))
LOG_SETTLE = float(os.getenv("CLOUD_LOG_SETTLE_SECONDS", "90"))
INTERVAL = float(os.getenv("CLOUD_POLL_INTERVAL_SECONDS", "5"))
FINAL = "Completed"


def _download(target: Target, url: str) -> httpx.Response:
    """A CV link as the browser would follow it: absolute as it is, relative via the service."""
    if url.startswith("http"):
        return httpx.get(url, timeout=30)
    return target.stack.candidate.get(url)


def _erase(target: Target, admin: dict[str, str], who: CandidateRun) -> None:
    stack = target.stack
    session = login(stack.identity, who.email, who.password, f"the Candidate {who.record_id[:8]}")

    # The stored CV object, as a link minted just before the erasure and fetched after it.
    link = expect(
        stack.candidate.get(f"/candidates/me/cv/versions/{who.version_id}/file", headers=session),
        200,
        "candidate-service GET .../file before the erasure",
    )
    url = str(body(link, "candidate-service GET .../file")["url"])
    expect(_download(target, url), 200, "object store: the CV link before the erasure", local="200")

    requested = expect(
        stack.candidate.post("/candidates/me/deletion-request", headers=session),
        201,
        "candidate-service POST /candidates/me/deletion-request",
    )
    assert (
        body(requested, "candidate-service POST /candidates/me/deletion-request").get("status")
        == "Requested"
    ), "candidate-service: a new deletion request is not 'Requested'"

    listed = expect(
        stack.candidate.get(
            "/admin/deletion-requests", params={"status": "Requested"}, headers=admin
        ),
        200,
        "candidate-service GET /admin/deletion-requests",
    ).json()
    mine = [r for r in listed if isinstance(r, dict) and r.get("record_id") == who.record_id]
    assert mine, (
        "candidate-service GET /admin/deletion-requests: the Candidate's request is not listed, "
        "local lists every request that is Requested"
    )
    request_id = mine[0]["id"]

    fulfilled = expect(
        stack.candidate.post(f"/admin/deletion-requests/{request_id}/fulfil", headers=admin),
        200,
        "candidate-service POST /admin/deletion-requests/{id}/fulfil (the whole erasure)",
    )
    result = body(fulfilled, "candidate-service POST .../fulfil")
    # ai-matching unreachable at that moment leaves it Completed_Pending_Downstream; a retry
    # finishes it.
    for _ in range(3):
        if result.get("status") == FINAL:
            break
        result = body(
            expect(
                stack.candidate.post(f"/admin/deletion-requests/{request_id}/retry", headers=admin),
                200,
                "candidate-service POST /admin/deletion-requests/{id}/retry",
            ),
            "candidate-service POST .../retry",
        )
    assert result.get("status") == FINAL, (
        f"candidate-service: the erasure ended {result.get('status')!r} "
        f"(last error {result.get('last_error_code')!r}), local ends 'Completed'"
    )

    expect(
        stack.candidate.get(f"/admin/candidates/{who.record_id}/erasure-tombstone", headers=admin),
        200,
        "candidate-service GET /admin/candidates/{id}/erasure-tombstone (the erasure record)",
    )
    for path in ("", "/cv", "/timeline", "/file"):
        expect(
            stack.candidate.get(f"/admin/candidates/{who.record_id}{path}", headers=admin),
            404,
            f"candidate-service GET /admin/candidates/{{id}}{path} after the erasure (rows gone)",
            local="404",
        )
    for path in ("/candidates/me", "/candidates/me/cv"):
        expect(
            stack.candidate.get(path, headers=session),
            404,
            f"candidate-service GET {path} after the erasure (rows gone)",
            local="404",
        )
    found = expect(
        stack.candidate.get("/admin/candidates", params={"q": who.name}, headers=admin),
        200,
        "candidate-service GET /admin/candidates?q= after the erasure",
    ).json()
    assert not any(
        item.get("id") == who.record_id for item in found.get("items", []) if isinstance(item, dict)
    ), "candidate-service: the erased Candidate is still found by name in the admin search"

    after = _download(target, url)
    assert after.status_code in (403, 404), (
        f"object store: the CV link answers {after.status_code} after the erasure, expected the "
        "object gone (404, or 403 where S3 does not say which); local returns 404"
    )


def test_each_candidate_of_the_run_is_erased_through_the_product_flow(
    target: Target, run_state: RunState
) -> None:
    if not run_state.candidates:
        pytest.skip("no Candidate was created in this run")
    admin = login(
        target.stack.identity, target.admin_email, target.admin_password, "the existing HL_Admin"
    )
    for who in run_state.candidates:
        _erase(target, admin, who)


@pytest.mark.slow
def test_what_ai_matching_derived_from_an_erased_candidate_is_forgotten(
    target: Target, run_state: RunState
) -> None:
    if not run_state.candidates or not run_state.jobs:
        pytest.skip("the run made no Candidate with a scored job")
    stack = target.stack
    who, job_id = run_state.candidates[0], run_state.jobs[0]
    admin = login(
        stack.identity, target.admin_email, target.admin_password, "the existing HL_Admin"
    )
    session = login(stack.identity, who.email, who.password, "the erased Candidate")

    def read() -> tuple[int, object, bool]:
        matches = stack.ai_matching.get(f"/admin/candidates/{who.record_id}/matches", headers=admin)
        mine = stack.ai_matching.get("/matches/me", headers=session)
        ranking = stack.ai_matching.get(f"/admin/jobs/{job_id}/ranking", headers=admin)
        ranked = ranking.status_code == 200 and any(
            isinstance(item, dict) and item.get("record_id") == who.record_id
            for item in ranking.json()
        )
        return matches.status_code, mine.json(), ranked

    def forgotten(state: tuple[int, object, bool]) -> bool:
        status, mine, ranked = state
        return (
            status == 404
            and isinstance(mine, dict)
            and mine.get("status") == "cv_not_confirmed"
            and not ranked
        )

    poll(
        read,
        forgotten,
        timeout=FORGET_TIMEOUT,
        interval=max(INTERVAL, 15),
        interface="ai-matching-service: what it derived from the erased Candidate",
        waiting_for="the Candidate's matches, scores and ranking to be gone",
        describe=lambda s: (
            f"admin matches {s[0]}, the Candidate's own matches "
            f"{'list' if isinstance(s[1], list) else s[1]}, still ranked: {s[2]}"
        ),
    )


def test_no_invented_value_is_in_a_log_group(
    target: Target, run_state: RunState, aws: Aws | None
) -> None:
    if target.where != "cloud":
        pytest.skip("CloudWatch exists only in an Environment")
    if aws is None:
        pytest.skip("searching the logs needs AWS access: set CLOUD_AWS_REGION")
    logs = aws.logs()
    groups = log_groups(logs, aws.env_name)
    assert groups, (
        f"cloudwatch: no log group under /hasoub/{aws.env_name}/, local logs to its console"
    )
    since_ms = int(run_state.started_at * 1000) - 60_000
    time.sleep(LOG_SETTLE)  # logs reach CloudWatch a little after they are written

    # A control, so a clean search means something: the run's own sign-ins are in the logs.
    identity_group = f"/hasoub/{aws.env_name}/identity"
    assert identity_group in groups, f"cloudwatch: no log group {identity_group}"
    assert has_event(logs, identity_group, "/auth/login", since_ms=since_ms), (
        f"cloudwatch: {identity_group} holds no '/auth/login' line from this run, so a search of "
        "it proves nothing (logging, the log group, or CloudWatch's delay)"
    )

    found = search_logs(logs, groups, run_state.terms(), since_ms=since_ms)
    assert not found, (
        "cloudwatch: invented values of this run are in the logs (requirement 7.4): "
        + "; ".join(f"{group} holds {len(terms)} of them" for group, terms in sorted(found.items()))
        + ". Search the group for the run's marker to see which line."
    )


def test_no_invented_value_is_in_a_sentry_issue(target: Target, run_state: RunState) -> None:
    if target.where != "cloud":
        pytest.skip("Sentry is configured only in an Environment")
    sentry = sentrykit.from_environment()
    if sentry is None:
        pytest.skip("searching Sentry needs CLOUD_SENTRY_TOKEN and CLOUD_SENTRY_ORG")
    hours = max(1, int((time.time() - run_state.started_at) / 3600) + 2)
    leaked = [t for t in run_state.terms() if sentry.issues_matching(t, hours=hours) > 0]
    assert not leaked, (
        f"sentry: {len(leaked)} invented value(s) of this run are in Sentry issues "
        "(requirement 7.4); search the issues for the run's marker"
    )
