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
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "e2e"))
from harness import Stack, cloud_base_url, remote_stack, start_stack  # noqa: E402

LOCAL_SERVICES = ["identity", "candidate", "job", "application", "ai_matching"]
LOCAL_ADMIN_EMAIL = "cloudcheck.local.seed@example.org"
LOCAL_ADMIN_PASSWORD = "Cc-local-seed-admin-1Aa!"


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "cloud: check against a deployed Environment")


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
                "TOKEN_NOTIFIER": "logging",
            },
            "candidate": {"REMINDER_TRIGGER": "disabled"},
            "job": {"EXPIRY_SWEEP_TRIGGER": "disabled"},
        }
        with start_stack(LOCAL_SERVICES, envs, seed_admin=True, from_env_example=True) as stack:
            yield Target(stack, LOCAL_ADMIN_EMAIL, LOCAL_ADMIN_PASSWORD, "local")
    else:
        pytest.skip("CLOUD_BASE_URL is not set: no Environment to check")


@pytest.fixture(scope="session")
def run_id() -> str:
    """Names this run's accounts and data; set CLOUD_RUN_ID to reuse one."""
    return os.getenv("CLOUD_RUN_ID", "").strip() or uuid.uuid4().hex[:8]
