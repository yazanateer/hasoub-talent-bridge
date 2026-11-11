from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import Settings, resolve_audit_page_size


def test_settings_fail_fast_when_database_url_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    # Settings also reads ./.env; run from an empty directory so a local .env
    # cannot supply the key.
    monkeypatch.chdir(tmp_path)

    with pytest.raises(ValidationError) as exc_info:
        Settings()

    missing = [error["loc"] for error in exc_info.value.errors() if error["type"] == "missing"]
    assert ("database_url",) in missing


def test_settings_defaults_identify_candidate_service(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy")
    monkeypatch.delenv("SERVICE_NAME", raising=False)

    assert Settings().service_name == "candidate-service"


@pytest.mark.parametrize(
    ("raw", "limit", "expected"),
    [
        (None, None, 50),
        ("abc", None, 50),
        ("", None, 50),
        ("25", None, 25),
        ("0", None, 1),
        ("-7", None, 1),
        ("1000", None, 100),
        ("inf", None, 100),
        ("25", 10, 10),
        ("25", 500, 100),
        ("25", 0, 1),
    ],
)
def test_audit_page_size_always_resolves_into_bounds(
    raw: str | None, limit: int | None, expected: int
) -> None:
    assert resolve_audit_page_size(raw, limit) == expected


def test_ai_notes_token_has_no_code_default(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy")
    monkeypatch.delenv("INTERNAL_AI_NOTES_TOKEN", raising=False)
    monkeypatch.chdir(tmp_path)

    assert Settings().internal_ai_notes_token is None
