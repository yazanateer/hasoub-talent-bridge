"""Fixtures for the cloud Integration_Checks (infra-baseline 5.1; requirements 8.1 to 8.4).

The checks drive an Environment through its Public_Origin, as the SPA does:

    CLOUD_BASE_URL=https://<public origin> \\
    CLOUD_ADMIN_EMAIL=<an existing HL_Admin> CLOUD_ADMIN_PASSWORD=<its password> \\
    uv run pytest ../../tests/cloud -m cloud            # from a service directory

They create their own accounts, ``cloudcheck.<run id>.<role>@example.org``, with invented
content only (8.4). With ``CLOUD_BASE_URL`` unset they skip. ``CLOUD_CHECKS_LOCAL=1`` runs
the same checks against the local stack instead (``DATABASE_URL`` set, the ``*_e2e``
databases as in tests/e2e/threads/README.md): the local implementations are what the cloud
ones must behave like, so a check that passes there and fails in the cloud is a difference
(8.3), and a check that fails there is a bug in the check.
"""

import os
import sys
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "e2e"))
import awskit  # noqa: E402
from harness import Stack, cloud_base_url, remote_stack, start_stack  # noqa: E402
from inbox import ImapInbox, Inbox, SmtpInbox  # noqa: E402

LOCAL_SERVICES = ["identity", "candidate", "job", "application", "ai_matching"]
LOCAL_ADMIN_EMAIL = "cloudcheck.local.seed@example.org"
LOCAL_ADMIN_PASSWORD = "Cc-local-seed-admin-1Aa!"


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "cloud: check against a deployed Environment")
    config.addinivalue_line("markers", "slow: waits many minutes (deselect with -m 'not slow')")


@dataclass
class Target:
    stack: Stack
    admin_email: str
    admin_password: str
    where: str  # "cloud" or "local"


@pytest.fixture(scope="session")
def target() -> Iterator[Target]:
    origin = cloud_base_url()
    if origin:
        email = os.getenv("CLOUD_ADMIN_EMAIL", "").strip()
        password = os.getenv("CLOUD_ADMIN_PASSWORD", "")
        if not email or not password:
            pytest.fail(
                "CLOUD_BASE_URL is set, so CLOUD_ADMIN_EMAIL and CLOUD_ADMIN_PASSWORD must be "
                "too: the checks create their accounts through an existing HL_Admin."
            )
        with remote_stack(origin) as stack:
            yield Target(stack, email, password, "cloud")
    elif os.getenv("CLOUD_CHECKS_LOCAL") == "1":
        envs = {
            "identity": {
                "SEED_ADMIN_EMAIL": LOCAL_ADMIN_EMAIL,
                "SEED_ADMIN_PASSWORD": LOCAL_ADMIN_PASSWORD,
                "TOKEN_NOTIFIER": "email",
            },
            "candidate": {"REMINDER_TRIGGER": "disabled"},
            "job": {"EXPIRY_SWEEP_TRIGGER": "disabled"},
        }
        with start_stack(LOCAL_SERVICES, envs, seed_admin=True, from_env_example=True) as stack:
            yield Target(stack, LOCAL_ADMIN_EMAIL, LOCAL_ADMIN_PASSWORD, "local")
    else:
        pytest.skip("CLOUD_BASE_URL is not set: no Environment to check")


@dataclass
class CandidateRun:
    """A Candidate this run created, with what the erasure check needs to find them again."""

    email: str
    password: str
    name: str
    record_id: str
    version_id: str


@dataclass
class RunState:
    """What this run created, so it can be erased and cleaned up at the end (5.3).

    Every check that makes an account, a Candidate or a job records it here.
    """

    run_id: str
    started_at: float
    accounts: dict[str, str] = field(default_factory=dict)  # address -> account id
    candidates: list[CandidateRun] = field(default_factory=list)
    jobs: list[str] = field(default_factory=list)

    @property
    def marker(self) -> str:
        """An invented token put into every profile, CV and job of the run, to search for."""
        return f"CCMARK{self.run_id}"

    def terms(self) -> list[str]:
        """What must not appear in a log or an error report: the marker, names, addresses."""
        found = [self.marker]
        for candidate in self.candidates:
            found += [candidate.name, candidate.email]
        return list(dict.fromkeys(found))


def cleanup(target: Target, state: RunState) -> list[str]:
    """Close the run's jobs and disable its accounts, so the suite can run again (8.5).

    Returns what it could not do. The first HL_Admin, whose credentials the run was given, is
    left as it was.
    """
    from cloudkit import login

    identity = target.stack.identity
    problems: list[str] = []
    try:
        admin = login(identity, target.admin_email, target.admin_password, "the existing HL_Admin")
    except AssertionError as failure:
        return [f"could not sign in to clean up: {failure}"]
    for job_id in state.jobs:
        closed = target.stack.job.post(
            f"/admin/jobs/{job_id}/status", json={"status": "Closed"}, headers=admin
        )
        if closed.status_code not in (200, 409):  # 409: it was closed already
            problems.append(f"job {job_id}: closing returned {closed.status_code}")
    for address, account_id in state.accounts.items():
        disabled = identity.patch(
            f"/accounts/{account_id}/state", json={"account_state": "Disabled"}, headers=admin
        )
        if disabled.status_code != 200:
            problems.append(f"account {address}: disabling returned {disabled.status_code}")
    return problems


@pytest.fixture(scope="session")
def run_state(target: Target, run_id: str) -> Iterator[RunState]:
    state = RunState(run_id=run_id, started_at=time.time())
    yield state
    problems = cleanup(target, state)
    if problems:
        raise AssertionError("the run's cleanup is incomplete: " + "; ".join(problems))


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """The erasure checks run last: they erase what the others made."""
    items.sort(key=lambda item: item.module.__name__ == "test_erasure")  # type: ignore[attr-defined]


@pytest.fixture(scope="session")
def run_id() -> str:
    """Names this run's accounts and data; set CLOUD_RUN_ID to reuse one."""
    return os.getenv("CLOUD_RUN_ID", "").strip() or uuid.uuid4().hex[:8]


@pytest.fixture(scope="session")
def inbox(target: Target) -> Inbox | None:
    """Where an email can be read: the local sink, or the team's mailbox when it is given."""
    if target.where == "local":
        return SmtpInbox(target.stack.smtp)
    host = os.getenv("CLOUD_INBOX_IMAP_HOST", "").strip()
    user = os.getenv("CLOUD_INBOX_IMAP_USER", "").strip()
    password = os.getenv("CLOUD_INBOX_IMAP_PASSWORD", "")
    if not (host and user and password):
        return None
    return ImapInbox(host, user, password)


@pytest.fixture(scope="session")
def inbox_address(target: Target, run_id: str) -> str:
    """The address the email check signs up with: the team's mailbox, or a local one."""
    if target.where == "local":
        return f"cloudcheck.{run_id}.inbox@example.org"
    return os.getenv("CLOUD_INBOX_ADDRESS", "").strip() or os.getenv("CLOUD_INBOX_IMAP_USER", "")


@pytest.fixture(scope="session")
def aws(target: Target) -> awskit.Aws | None:
    """Access to the Environment's AWS account, when CLOUD_AWS_REGION is given."""
    return awskit.from_environment() if target.where == "cloud" else None


def pytest_report_header(config: pytest.Config) -> list[str]:
    """What this run is set up to check, so a skip is not a surprise."""
    origin = cloud_base_url()
    local = os.getenv("CLOUD_CHECKS_LOCAL") == "1"
    inbox_set = all(os.getenv(v) for v in ("CLOUD_INBOX_IMAP_HOST", "CLOUD_INBOX_IMAP_USER"))
    aws_set = awskit.from_environment() is not None
    return [
        f"cloud checks: {origin or ('the local stack' if local else 'no target')}",
        "cloud checks: AWS access (Worker restart, SES count): "
        + ("yes" if aws_set else "no, CLOUD_AWS_REGION is not set"),
        "cloud checks: the team's inbox (email received): "
        + ("yes" if inbox_set else "no, CLOUD_INBOX_IMAP_* is not set"),
    ]
