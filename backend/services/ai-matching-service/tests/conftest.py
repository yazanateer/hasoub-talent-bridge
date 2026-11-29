import os
from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

# app.main executes ``app = create_app()`` at import time, which requires a valid
# DATABASE_URL. Importing app.main happens during pytest collection, before any
# fixture can set the env. Provide a dummy value only for this import when none is
# set, then restore the original so the integration-test skip contract (skip when
# DATABASE_URL is unset) is preserved for the rest of the suite.
_original_database_url = os.environ.get("DATABASE_URL")
if _original_database_url is None:
    os.environ["DATABASE_URL"] = "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy"

from app.main import create_app  # noqa: E402

if _original_database_url is None:
    del os.environ["DATABASE_URL"]

requires_db = pytest.mark.skipif(
    not os.getenv("DATABASE_URL"),
    reason="DATABASE_URL not set; skipping integration test",
)


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "integration: marks tests that require a database")
    config.addinivalue_line(
        "markers",
        "performance: full-size timing checks; run with RUN_PERFORMANCE_TESTS=1 -m performance",
    )
    config.addinivalue_line(
        "markers", "slow: takes minutes; runs only with RUN_PERFORMANCE_TESTS=1 (job-alerts 5.2)"
    )


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture
async def db_session() -> AsyncIterator[AsyncSession]:
    """A session inside an outer transaction that is rolled back after the test.

    Service commits and rollbacks act on savepoints, so tests leave no rows behind.
    Use only from tests marked ``requires_db``.
    """
    engine = create_async_engine(os.environ["DATABASE_URL"])
    async with engine.connect() as connection:
        outer = await connection.begin()
        session = AsyncSession(
            bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        try:
            yield session
        finally:
            await session.close()
            await outer.rollback()
    await engine.dispose()
