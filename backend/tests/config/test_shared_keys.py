"""Cross-service `.env.example` consistency (ui-integration-and-demo-readiness 12.1, 12.2).

Values that two services must share are equal, and the demo values connect the
services over HTTP. Stdlib only; run from any service directory:
`uv run pytest ../../tests/config`.
"""

from pathlib import Path

import pytest

SERVICES = Path(__file__).resolve().parents[2] / "services"


def _env(service: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in (SERVICES / service / ".env.example").read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    return values


SHARED = [
    # (service, key) pairs that must hold the same value.
    [
        ("identity-service", "IDENTITY_INTERNAL_API_KEY"),
        ("candidate-service", "IDENTITY_INTERNAL_API_KEY"),
        ("job-service", "IDENTITY_INTERNAL_API_KEY"),
        ("application-service", "IDENTITY_INTERNAL_API_KEY"),
    ],
    [
        ("job-service", "JOB_INTERNAL_API_KEY"),
        ("ai-matching-service", "JOB_SERVICE_INTERNAL_API_KEY"),
        ("application-service", "JOB_INTERNAL_API_KEY"),
    ],
    [
        ("job-service", "APPLICATION_INTERNAL_API_KEY"),
        ("application-service", "APPLICATION_INTERNAL_API_KEY"),
    ],
    [
        ("candidate-service", "INTERNAL_SERVICE_KEY"),
        ("ai-matching-service", "INTERNAL_SERVICE_KEY"),
        ("application-service", "CANDIDATE_INTERNAL_KEY"),
    ],
    [
        ("candidate-service", "INTERNAL_AI_NOTES_TOKEN"),
        ("ai-matching-service", "INTERNAL_AI_NOTES_TOKEN"),
    ],
]


@pytest.mark.parametrize("group", SHARED, ids=lambda g: g[0][1])
def test_shared_values_are_equal(group: list[tuple[str, str]]) -> None:
    values = {(service, key): _env(service).get(key) for service, key in group}
    assert None not in values.values(), f"missing key: {values}"
    assert len(set(values.values())) == 1, f"values differ: {values}"


@pytest.mark.parametrize(
    ("service", "key"),
    [
        ("job-service", "REFERRAL_COUNT_SOURCE_KIND"),
        ("ai-matching-service", "JOB_SOURCE_KIND"),
        ("ai-matching-service", "NOTES_SOURCE_KIND"),
    ],
)
def test_demo_source_kinds_use_http(service: str, key: str) -> None:
    assert _env(service)[key] == "http"


def test_identity_sends_tokens_through_the_email_sink() -> None:
    assert _env("identity-service")["TOKEN_NOTIFIER"] == "email"


def test_every_service_is_local_dev() -> None:
    for service in sorted(p.name for p in SERVICES.iterdir() if p.is_dir()):
        if (SERVICES / service / ".env.example").exists():
            assert _env(service)["APP_ENV"] == "dev", service
