import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

# app.main executes ``app = create_app()`` at import time, which requires a valid
# DATABASE_URL. Importing app.main happens during pytest collection, before any
# fixture can set the env. Provide a dummy value only for this import when none is
# set, then restore the original so the integration-test skip contract (skip when
# DATABASE_URL is unset) is preserved for the rest of the suite.
_original_database_url = os.environ.get("DATABASE_URL")
if _original_database_url is None:
    os.environ["DATABASE_URL"] = "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy"

from app import models  # noqa: E402,F401  (registers every table on Base.metadata)
from app.db.base import Base  # noqa: E402
from app.main import create_app  # noqa: E402

if _original_database_url is None:
    del os.environ["DATABASE_URL"]

requires_db = pytest.mark.skipif(
    not os.getenv("DATABASE_URL"),
    reason="DATABASE_URL not set; skipping integration test",
)


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "integration: marks tests that require a database")


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture
async def db_engine() -> AsyncIterator[AsyncEngine]:
    """Engine for integration tests; skips the test when DATABASE_URL is unset."""
    url = os.getenv("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL not set; skipping integration test")
    engine = create_async_engine(url, poolclass=NullPool)
    yield engine
    await engine.dispose()


@asynccontextmanager
async def rollback_session(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """A session whose commits become savepoints inside one outer transaction.

    The outer transaction is always rolled back, so tests never leave data behind
    and never touch rows that already exist in the database. Tables are created
    inside the same transaction when the database has not been migrated.
    """
    async with engine.connect() as connection:
        transaction = await connection.begin()
        await connection.run_sync(Base.metadata.create_all)
        session = AsyncSession(
            bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        try:
            yield session
        finally:
            await session.close()
            await transaction.rollback()


@pytest.fixture
async def db(db_engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    async with rollback_session(db_engine) as session:
        yield session
