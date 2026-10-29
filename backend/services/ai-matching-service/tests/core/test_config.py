from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import Settings, resolve_ocr_sufficiency_threshold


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


def test_settings_defaults_identify_ai_matching_service(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy")
    monkeypatch.delenv("SERVICE_NAME", raising=False)

    assert Settings().service_name == "ai-matching-service"


@pytest.mark.parametrize(
    ("raw", "expected"), [(None, 40), ("", 40), ("abc", 40), ("0", 40), ("-5", 40), ("120", 120)]
)
def test_ocr_threshold_falls_back_to_a_positive_default(raw: str | None, expected: int) -> None:
    assert resolve_ocr_sufficiency_threshold(raw) == expected
