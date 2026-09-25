import pytest
from httpx import AsyncClient

from app.core.config import get_settings


@pytest.fixture(autouse=True)
def _dummy_db_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Provide a dummy DATABASE_URL so Settings validation passes.

    get_settings is lru_cache'd and the ``client`` fixture builds the app via
    create_app() -> get_settings(). Set the dummy env and clear the cache before
    the client fixture runs so the dummy Settings is used and never a stale one.
    /health/live performs no dependency check, so a valid dummy URL is enough and
    no real database connection is opened.
    """
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy")
    get_settings.cache_clear()


async def test_health_live_returns_200_without_db(client: AsyncClient) -> None:
    response = await client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "alive"}
