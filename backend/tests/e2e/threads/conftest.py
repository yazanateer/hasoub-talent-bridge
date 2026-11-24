"""Fixtures for the threads end-to-end tests (threads Requirement 25).

The local-stack machinery lives in ``../harness.py`` (shared with the demo
end-to-end test); this file only chooses the services and their settings.
"""

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from harness import (  # noqa: E402
    PASSWORD,
    SEED_ADMIN_PASSWORD,
    CaughtEmail,
    SmtpCatcher,
    Stack,
    start_stack,
)

__all__ = ["PASSWORD", "CaughtEmail", "SmtpCatcher", "Stack"]

SEED_ADMIN_EMAIL = "e2e-seed-admin@example.com"


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "e2e: end-to-end test against the local stack")


@pytest.fixture(scope="session")
def stack() -> Iterator[Stack]:
    envs = {
        "identity": {
            "TOKEN_NOTIFIER": "logging",
            "SEED_ADMIN_EMAIL": SEED_ADMIN_EMAIL,
            "SEED_ADMIN_PASSWORD": SEED_ADMIN_PASSWORD,
        },
        "candidate": {
            "NOTIFIER": "email",
            "REMINDER_TRIGGER": "disabled",
            "AI_MATCHING_SERVICE_BASE_URL": "http://127.0.0.1:9",
            "THREAD_NOTIFICATION_WINDOW_MINUTES": "30",
        },
        "job": {
            "THREAD_NOTIFIER": "email",
            "EXPIRY_SWEEP_TRIGGER": "disabled",
            "THREAD_NOTIFICATION_WINDOW_MINUTES": "30",
        },
    }
    with start_stack(["identity", "candidate", "job"], envs) as running:
        yield running


@pytest.fixture(scope="session")
def admin(stack: Stack) -> dict[str, str]:
    return stack.login(SEED_ADMIN_EMAIL, SEED_ADMIN_PASSWORD)
