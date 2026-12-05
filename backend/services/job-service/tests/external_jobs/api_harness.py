"""An HTTP harness for the HL_Admin feed endpoints: the real app with the caller's
session, the database session (rolled back after the test) and the clock injected."""

import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_clock, get_current_session
from app.db.session import get_session
from app.main import create_app
from app.services.errors import AuthenticationRequired
from app.services.session import Role, Session
from tests.external_jobs.builders import NOW

ADMIN = Session(account_id=uuid.UUID(int=101), role=Role.HL_ADMIN)
CANDIDATE = Session(account_id=uuid.UUID(int=102), role=Role.CANDIDATE)
REFERRER = Session(account_id=uuid.UUID(int=103), role=Role.REFERRER)


@dataclass
class ApiHarness:
    app: FastAPI
    client: AsyncClient
    db: AsyncSession
    session: Session | None = ADMIN
    now: datetime = NOW
    overrides: dict[Callable[..., Any], Callable[..., Any]] = field(default_factory=dict)

    def as_(self, session: Session | None) -> "ApiHarness":
        self.session = session
        return self


@pytest.fixture
async def api(db_session: AsyncSession) -> AsyncIterator[ApiHarness]:
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        harness = ApiHarness(app=app, client=client, db=db_session)

        async def current_session() -> Session:
            if harness.session is None:
                raise AuthenticationRequired()
            return harness.session

        app.dependency_overrides[get_current_session] = current_session
        app.dependency_overrides[get_session] = lambda: db_session
        app.dependency_overrides[get_clock] = lambda: lambda: harness.now
        yield harness
