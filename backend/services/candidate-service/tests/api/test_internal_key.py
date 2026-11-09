"""require_internal_key: the guard for /internal/matching/* (matching-and-scoring, task 1.1)."""

import pytest

from app.api.deps import require_internal_key
from app.core.config import Settings
from app.services.errors import AuthenticationRequired


def _settings(key: str = "dev-internal-key") -> Settings:
    return Settings(
        database_url="postgresql+asyncpg://dummy:dummy@localhost:5432/dummy",
        internal_service_key=key,
    )


def test_matching_key_passes() -> None:
    require_internal_key(x_internal_key="dev-internal-key", settings=_settings())


def test_missing_key_is_unauthenticated() -> None:
    with pytest.raises(AuthenticationRequired):
        require_internal_key(x_internal_key=None, settings=_settings())


def test_empty_key_is_unauthenticated() -> None:
    with pytest.raises(AuthenticationRequired):
        require_internal_key(x_internal_key="", settings=_settings())


def test_wrong_key_is_unauthenticated() -> None:
    with pytest.raises(AuthenticationRequired):
        require_internal_key(x_internal_key="not-the-key", settings=_settings())


def test_key_comes_from_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy")
    monkeypatch.setenv("INTERNAL_SERVICE_KEY", "per-env-secret")

    require_internal_key(x_internal_key="per-env-secret", settings=Settings())
    with pytest.raises(AuthenticationRequired):
        require_internal_key(x_internal_key="dev-internal-key", settings=Settings())


def test_default_key_is_the_documented_local_placeholder(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy")
    monkeypatch.delenv("INTERNAL_SERVICE_KEY", raising=False)

    assert Settings().internal_service_key == "dev-internal-key"
