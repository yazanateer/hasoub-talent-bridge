"""Fixtures for the referral-requests end-to-end test (referral-requests 13.10-13.12).

The local-stack machinery lives in ``../harness.py``; this file only chooses the
services and their settings. Skipped without a local stack; no AWS is used.
"""

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from harness import SEED_ADMIN_PASSWORD, Stack, start_stack  # noqa: E402

SEED_ADMIN_EMAIL = "e2e-referrals-admin@example.com"
SERVICES = ["identity", "candidate", "job", "application"]


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "e2e: end-to-end test against the local stack")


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
