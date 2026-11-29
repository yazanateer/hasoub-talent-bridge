import os
from collections.abc import Iterator

import pytest
from httpx import AsyncClient

from app.core.config import get_settings
from app.db.session import get_engine, get_sessionmaker
from tests.conftest import requires_db

DUMMY_DATABASE_URL = "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy"
# Nothing listens on port 1, so connecting fails fast with "connection refused".
UNREACHABLE_DATABASE_URL = "postgresql+asyncpg://dummy:dummy@127.0.0.1:1/dummy"


def _clear_caches() -> None:
    get_settings.cache_clear()
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()


@pytest.fixture(autouse=True)
def _fresh_settings() -> Iterator[None]:
    """Rebuild Settings, engine and sessionmaker from the env of each test.

    All three are lru_cache'd; the cached engine is also bound to the event loop
    of the test that created it, so it must not leak into the next test.
    """
    _clear_caches()
    yield
    _clear_caches()


# Requested before ``client`` so the env is in place when create_app() reads it.
@pytest.fixture
def dummy_db_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", DUMMY_DATABASE_URL)
    # Empty, so a developer's own .env cannot change the reported version.
    monkeypatch.setenv("GIT_SHA", "")
    _clear_caches()


@pytest.fixture
def unreachable_db_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", UNREACHABLE_DATABASE_URL)
    _clear_caches()


@pytest.mark.usefixtures("dummy_db_env")
async def test_health_live_returns_200_without_db(client: AsyncClient) -> None:
    # /health/live performs no dependency check, so a valid dummy URL is enough
    # and no real database connection is opened.
    response = await client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "alive", "version": "local"}


@pytest.mark.usefixtures("dummy_db_env")
async def test_health_live_reports_the_commit_of_the_build(
    monkeypatch: pytest.MonkeyPatch, client: AsyncClient
) -> None:
    """infra-baseline 1.1: the image build sets GIT_SHA; /health/live shows it (7.7)."""
    monkeypatch.setenv("GIT_SHA", "  a1b2c3d  ")
    get_settings.cache_clear()

    response = await client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "alive", "version": "a1b2c3d"}


@pytest.mark.usefixtures("unreachable_db_env")
async def test_health_ready_returns_503_when_db_unreachable(client: AsyncClient) -> None:
    response = await client.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}


@pytest.mark.integration
@requires_db
async def test_health_ready_returns_200_when_db_reachable(client: AsyncClient) -> None:
    assert os.getenv("DATABASE_URL")

    response = await client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    await get_engine().dispose()
