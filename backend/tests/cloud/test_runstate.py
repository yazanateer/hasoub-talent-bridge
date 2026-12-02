"""The run registry, its cleanup, and the log and Sentry searches: no Environment needed."""

import json
from typing import Any

import httpx
import pytest
from awskit import has_event, log_groups, search_logs
from botocore.stub import Stubber
from conftest import CandidateRun, RunState, Target, cleanup
from harness import SmtpCatcher, Stack
from sentrykit import Sentry


def _state() -> RunState:
    state = RunState(run_id="ab12cd34", started_at=1_700_000_000.0)
    state.accounts = {"a@example.org": "id-a", "b@example.org": "id-b"}
    state.jobs = ["job-1"]
    state.candidates = [
        CandidateRun("a@example.org", "pw", "Layla Cloudcheck ab12cd34", "rec-1", "ver-1"),
        CandidateRun("b@example.org", "pw", "Samir Cloudcheck ab12cd34", "rec-2", "ver-2"),
    ]
    return state


def test_the_marker_and_terms_name_what_must_not_leak() -> None:
    state = _state()
    assert state.marker == "CCMARKab12cd34"
    assert state.terms() == [
        "CCMARKab12cd34",
        "Layla Cloudcheck ab12cd34",
        "a@example.org",
        "Samir Cloudcheck ab12cd34",
        "b@example.org",
    ]


def _target(handler: Any) -> Target:
    def client(prefix: str) -> httpx.Client:
        return httpx.Client(base_url=f"https://x{prefix}", transport=httpx.MockTransport(handler))

    stack = Stack(
        clients={"identity": client("/api/identity"), "job": client("/api/jobs")},
        ports={},
        smtp=SmtpCatcher(),
        frontend="https://x",
        remote=True,
    )
    return Target(stack, "seed@example.org", "seed-pw", "cloud")


def test_cleanup_closes_the_jobs_and_disables_the_accounts() -> None:
    calls: list[tuple[str, str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        content = json.loads(request.content) if request.content else None
        calls.append((request.method, request.url.path, content))
        if request.url.path.endswith("/auth/login"):
            return httpx.Response(200, json={"access_token": "t"})
        return httpx.Response(200, json={})

    assert cleanup(_target(handler), _state()) == []
    assert ("POST", "/api/jobs/admin/jobs/job-1/status", {"status": "Closed"}) in calls
    for account_id in ("id-a", "id-b"):
        assert (
            "PATCH",
            f"/api/identity/accounts/{account_id}/state",
            {"account_state": "Disabled"},
        ) in calls
    # The seed admin the run signed in with is never disabled.
    assert not any("seed" in path for _, path, _ in calls)


def test_cleanup_reports_what_it_could_not_do_and_accepts_a_job_already_closed() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/auth/login"):
            return httpx.Response(200, json={"access_token": "t"})
        if request.url.path.endswith("/status") and "jobs" in request.url.path:
            return httpx.Response(409)
        if "id-b" in request.url.path:
            return httpx.Response(500)
        return httpx.Response(200, json={})

    problems = cleanup(_target(handler), _state())
    assert problems == ["account b@example.org: disabling returned 500"]


def test_cleanup_without_a_session_says_so() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"code": "invalid_credentials"}})

    problems = cleanup(_target(handler), _state())
    assert len(problems) == 1
    assert problems[0].startswith("could not sign in to clean up")


def _logs() -> Any:
    import boto3

    return boto3.client(
        "logs", region_name="eu-central-1", aws_access_key_id="x", aws_secret_access_key="y"
    )


def test_the_log_groups_are_the_environments_own() -> None:
    logs = _logs()
    with Stubber(logs) as stub:
        stub.add_response(
            "describe_log_groups",
            {
                "logGroups": [
                    {"logGroupName": "/hasoub/dev/job"},
                    {"logGroupName": "/hasoub/dev/ai"},
                ]
            },
            {"logGroupNamePrefix": "/hasoub/dev/"},
        )
        assert log_groups(logs, "dev") == ["/hasoub/dev/ai", "/hasoub/dev/job"]


def test_has_event_quotes_the_term_and_reads_every_page() -> None:
    logs = _logs()
    with Stubber(logs) as stub:
        stub.add_response(
            "filter_log_events",
            {"events": [], "nextToken": "n"},
            {"logGroupName": "g", "filterPattern": '"a \\"b\\" c"', "startTime": 5},
        )
        stub.add_response(
            "filter_log_events",
            {"events": [{"message": "x"}]},
            {
                "logGroupName": "g",
                "filterPattern": '"a \\"b\\" c"',
                "startTime": 5,
                "nextToken": "n",
            },
        )
        assert has_event(logs, "g", 'a "b" c', since_ms=5) is True


def test_search_logs_names_the_group_and_the_term_but_never_the_line() -> None:
    logs = _logs()
    with Stubber(logs) as stub:
        for group, term, hit in (("g1", "one", False), ("g1", "two", True), ("g2", "one", False)):
            stub.add_response(
                "filter_log_events",
                {"events": [{"message": "SECRET"}] if hit else []},
                {"logGroupName": group, "filterPattern": f'"{term}"', "startTime": 1},
            )
        found: dict[str, list[str]] = {}
        for group, terms in (("g1", ["one", "two"]), ("g2", ["one"])):
            found.update(search_logs(logs, [group], terms, since_ms=1))
    assert found == {"g1": ["two"]}
    assert "SECRET" not in str(found)


def test_sentry_counts_the_issues_a_term_matches() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=[{"id": "1"}, {"id": "2"}])

    sentry = Sentry("tok", "hasoub", "https://de.sentry.io")
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert sentry.issues_matching("CCMARKx", hours=3, client=client) == 2
    request = seen[0]
    assert str(request.url).startswith("https://de.sentry.io/api/0/organizations/hasoub/issues/")
    assert request.url.params["query"] == "CCMARKx"
    assert request.url.params["statsPeriod"] == "3h"
    assert request.headers["authorization"] == "Bearer tok"


def test_sentry_refuses_to_call_a_failed_search_clean() -> None:
    transport = httpx.MockTransport(lambda r: httpx.Response(403))
    with (
        httpx.Client(transport=transport) as client,
        pytest.raises(AssertionError, match="returned 403"),
    ):
        Sentry("tok", "hasoub").issues_matching("x", hours=1, client=client)
