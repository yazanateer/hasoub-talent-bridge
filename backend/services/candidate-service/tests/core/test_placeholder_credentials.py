"""Placeholder credentials are refused outside dev (infra-baseline 2.12; 5.5, 4.8).

Every credential in ``.env.example`` is listed in ``PLACEHOLDER_CREDENTIALS`` with its
example value. With ``APP_ENV=aws-dev``, each one in use and still at that value
stops start-up naming the setting, never the value; with ``APP_ENV=dev`` every
example value works, so the local setup keeps running.
"""

import re
from pathlib import Path

import pytest
from shared.config.placeholders import read_env_example
from shared.config.testing import provisioned_credentials

from app.core.config import (
    PLACEHOLDER_CREDENTIALS,
    InternalApiKeyConfigError,
    Settings,
    check_placeholder_credentials,
    get_settings,
)

EXAMPLE = read_env_example(Path(__file__).resolve().parents[2] / ".env.example")
# Settings whose names look like credentials but hold none (lifetimes, switches).
NOT_CREDENTIALS: frozenset[str] = frozenset()
LOOKS_LIKE_A_CREDENTIAL = re.compile(r"KEY|SECRET|TOKEN|PASSWORD|DATABASE_URL")
REAL_DATABASE_URL = "postgresql+asyncpg://svc:a-real-password@db.internal:5432/svc"
# Switches that put every listed credential in use.
ALL_IN_USE: dict[str, object] = {
    "object_store_kind": "local",
    "candidate_activity_source_kind": "http",
}


def _real(name: str) -> str:
    return REAL_DATABASE_URL if name == "DATABASE_URL" else f"real-{name.lower()}-0123456789"


def _check(app_env: str = "aws-dev", **values: object) -> None:
    """Build the settings and run the start-up check, as the service does."""
    fields: dict[str, object] = {name.lower(): _real(name) for name in PLACEHOLDER_CREDENTIALS}
    fields.update(ALL_IN_USE)
    fields.update(values)
    # model_validate reads no environment variable and no .env file.
    settings = Settings.model_validate({**fields, "app_env": app_env})
    check_placeholder_credentials(settings)


def test_every_credential_in_env_example_is_listed() -> None:
    looking = {name for name in EXAMPLE if LOOKS_LIKE_A_CREDENTIAL.search(name)}

    assert looking - NOT_CREDENTIALS == set(PLACEHOLDER_CREDENTIALS)


@pytest.mark.parametrize("name", sorted(PLACEHOLDER_CREDENTIALS))
def test_the_example_value_is_listed_as_local(name: str) -> None:
    assert EXAMPLE[name] in PLACEHOLDER_CREDENTIALS[name]


def test_real_credentials_start_outside_dev() -> None:
    _check()


@pytest.mark.parametrize("name", sorted(PLACEHOLDER_CREDENTIALS))
def test_each_example_value_fails_start_up_outside_dev_naming_it(name: str) -> None:
    with pytest.raises(InternalApiKeyConfigError) as raised:
        _check(**{name.lower(): EXAMPLE[name]})

    assert name in str(raised.value)
    assert EXAMPLE[name] not in str(raised.value)  # the value never reaches a log


def test_dev_accepts_every_example_value() -> None:
    _check("dev", **{name.lower(): EXAMPLE[name] for name in PLACEHOLDER_CREDENTIALS})


def test_the_signing_key_counts_only_with_the_local_store() -> None:
    _check(object_store_kind="s3", object_store_signing_key=EXAMPLE["OBJECT_STORE_SIGNING_KEY"])


def test_the_application_key_counts_only_with_the_http_activity_source() -> None:
    _check(
        candidate_activity_source_kind="unavailable",
        application_internal_api_key=EXAMPLE["APPLICATION_INTERNAL_API_KEY"],
    )


def test_the_service_refuses_to_start(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.main import create_app

    for name in PLACEHOLDER_CREDENTIALS:
        monkeypatch.setenv(name, _real(name))
    for field, value in ALL_IN_USE.items():
        monkeypatch.setenv(
            field.upper(), str(value).lower() if isinstance(value, bool) else str(value)
        )
    monkeypatch.setenv("APP_ENV", "aws-dev")
    monkeypatch.setenv("DATABASE_URL", EXAMPLE["DATABASE_URL"])
    get_settings.cache_clear()
    try:
        with pytest.raises(InternalApiKeyConfigError, match="DATABASE_URL"):
            create_app()
    finally:
        get_settings.cache_clear()


SECRETS_MODULE = Path(__file__).resolve().parents[5] / "infra/modules/secrets/main.tf"
# Read by a local stand-in only, so the cloud secret store holds none.
LOCAL_ONLY: frozenset[str] = frozenset({"OBJECT_STORE_SIGNING_KEY"})


def test_every_credential_is_provisioned_in_the_cloud() -> None:
    """Without its parameter the local value stays, and the cloud Service refuses to start."""
    provisioned = provisioned_credentials(SECRETS_MODULE, "candidate")

    assert set(PLACEHOLDER_CREDENTIALS) - LOCAL_ONLY - provisioned == set()
