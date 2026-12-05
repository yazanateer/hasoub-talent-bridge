import os
import subprocess
import sys
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from shared.email.engine import DeliveryEngine
from shared.email.templates import TemplateRenderer
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

# app.main executes ``app = create_app()`` at import time, which requires a valid
# DATABASE_URL. Importing app.main happens during pytest collection, before any
# fixture can set the env. Provide a dummy value only for this import when none is
# set, then restore the original so the integration-test skip contract (skip when
# DATABASE_URL is unset) is preserved for the rest of the suite.
_original_database_url = os.environ.get("DATABASE_URL")
_PLACEHOLDER_DATABASE_URL = "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy"
if _original_database_url is None:
    os.environ["DATABASE_URL"] = _PLACEHOLDER_DATABASE_URL

from app.api.deps import get_clock  # noqa: E402
from app.db.session import get_session  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models.application import Application  # noqa: E402
from app.models.application_timeline import ApplicationTimelineEntry  # noqa: E402
from app.models.enums import ApplicationStatus, ReferralStatus  # noqa: E402
from app.models.referral_request import (  # noqa: E402
    ReferralRequest,
    ReferralRequestHistoryEntry,
)
from app.schemas.admin import ApplicationAdminDetail  # noqa: E402
from app.schemas.candidate import ApplicationCandidateRead, ApplyResult  # noqa: E402
from app.services.applications import ApplicationService  # noqa: E402
from app.services.email_delivery import SqlDeliveryStore  # noqa: E402
from app.services.notifications import NudgeNotifier  # noqa: E402
from app.services.nudges import Thresholds, validate_thresholds  # noqa: E402
from app.services.placement import PlacementService  # noqa: E402
from app.services.referral_notifications import EmailReferralNotifier  # noqa: E402
from app.services.referral_requests import ReferralRequestService  # noqa: E402
from app.services.session import Role, Session  # noqa: E402
from app.services.sweep import SweepService  # noqa: E402
from app.worker.handlers import WorkHandler  # noqa: E402
from app.worker.queue import Enqueue  # noqa: E402
from tests.fakes import (  # noqa: E402
    CapturingSender,
    FakeCandidateClient,
    FakeIdentityClient,
    FakeJobClient,
    RecordingNotifier,
    RecordingQueue,
    SettableClock,
)

if _original_database_url is None:
    del os.environ["DATABASE_URL"]

SERVICE_DIR = Path(__file__).resolve().parents[1]

requires_db = pytest.mark.skipif(
    not os.getenv("DATABASE_URL"),
    reason="DATABASE_URL not set; skipping integration test",
)


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "integration: marks tests that require a database")
    config.addinivalue_line("markers", "slow: performance checks (admin-dashboard NFR 1.1)")


def alembic(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=SERVICE_DIR,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture(autouse=True)
def _settings_can_always_be_built(monkeypatch: pytest.MonkeyPatch) -> None:
    """Some tests clear the settings cache. Keep a placeholder DATABASE_URL in the
    environment when none is set, so a later ``create_app()`` can rebuild Settings.
    The ``requires_db`` skip was already decided at collection time."""
    if not os.getenv("DATABASE_URL"):
        monkeypatch.setenv("DATABASE_URL", _PLACEHOLDER_DATABASE_URL)


@pytest.fixture(scope="session")
def migrated_database() -> None:
    """The schema at head, once per test session. Use only from ``requires_db`` tests."""
    result = alembic("upgrade", "head")
    assert result.returncode == 0, result.stderr


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture
async def sessionmaker(migrated_database: None) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """Real connections to the service database, emptied before each test.

    Not a rolled-back outer transaction: the row-lock, unique-violation and
    ``SKIP LOCKED`` behavior under test needs genuinely concurrent transactions.
    Use only from tests marked ``requires_db``.
    """
    engine = create_async_engine(os.environ["DATABASE_URL"], poolclass=NullPool)
    async with engine.begin() as connection:
        await connection.execute(
            text(
                "TRUNCATE referral_request_history, referral_request, "
                "application_timeline_entry, application, email_delivery"
            )
        )
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@dataclass
class Env:
    """The services under test wired to fakes, a settable clock and a real database."""

    sessionmaker: async_sessionmaker[AsyncSession]
    jobs: FakeJobClient = field(default_factory=FakeJobClient)
    candidates: FakeCandidateClient = field(default_factory=FakeCandidateClient)
    identity: FakeIdentityClient = field(default_factory=FakeIdentityClient)
    clock: SettableClock = field(default_factory=SettableClock)
    queue: RecordingQueue = field(default_factory=RecordingQueue)
    notifier: RecordingNotifier = field(default_factory=RecordingNotifier)
    # Referral emails: rendered by the real templates, captured instead of sent, and
    # recorded in this test's database.
    email_sender: CapturingSender = field(default_factory=CapturingSender)
    thresholds: Thresholds = field(default_factory=lambda: validate_thresholds(7, 14, 30))

    async def call[T](self, fn: Callable[[ApplicationService], Awaitable[T]]) -> T:
        async with self.sessionmaker() as db:
            service = ApplicationService(
                db, self.jobs, self.candidates, self.clock, self.queue.enqueue
            )
            return await fn(service)

    async def apply(self, session: Session, job_id: uuid.UUID) -> ApplyResult:
        return await self.call(lambda s: s.apply(session, "bearer-token", job_id))

    async def report(
        self, session: Session, application_id: uuid.UUID, target: ApplicationStatus
    ) -> ApplicationCandidateRead:
        return await self.call(lambda s: s.self_report(session, application_id, target))

    async def override(
        self, session: Session, application_id: uuid.UUID, target: ApplicationStatus
    ) -> ApplicationAdminDetail:
        return await self.call(lambda s: s.override(session, application_id, target))

    async def new_application(
        self, session: Session, *statuses: ApplicationStatus, job_id: uuid.UUID | None = None
    ) -> uuid.UUID:
        """Apply to a fresh open job, then self-report through ``statuses`` in order."""
        job_id = job_id or self.jobs.add().id
        application_id = (await self.apply(session, job_id)).application.id
        for status in statuses:
            await self.report(session, application_id, status)
        return application_id

    async def row(self, application_id: uuid.UUID) -> Application:
        async with self.sessionmaker() as db:
            app = await db.get(Application, application_id)
            assert app is not None
            return app

    async def rows(self) -> Sequence[Application]:
        async with self.sessionmaker() as db:
            return (await db.scalars(select(Application))).all()

    async def timeline(self, application_id: uuid.UUID) -> Sequence[ApplicationTimelineEntry]:
        async with self.sessionmaker() as db:
            return (
                await db.scalars(
                    select(ApplicationTimelineEntry)
                    .where(ApplicationTimelineEntry.application_id == application_id)
                    .order_by(ApplicationTimelineEntry.id)
                )
            ).all()

    # --- referral-requests ------------------------------------------------------

    def email_engine(self) -> DeliveryEngine:
        return DeliveryEngine(
            sender=self.email_sender,
            renderer=TemplateRenderer(),
            store=SqlDeliveryStore(self.sessionmaker),
            max_attempts=2,
            dedup_window_seconds=600,
        )

    def referral_notifier(self) -> EmailReferralNotifier:
        return EmailReferralNotifier(
            self.email_engine(),
            self.identity,
            self.jobs,
            link_base_url="http://app.test",
        )

    def referral_service(self, db: AsyncSession) -> ReferralRequestService:
        return ReferralRequestService(
            db, self.jobs, self.candidates, self.clock, self.referral_notifier()
        )

    async def referrals[T](self, fn: Callable[[ReferralRequestService], Awaitable[T]]) -> T:
        async with self.sessionmaker() as db:
            return await fn(self.referral_service(db))

    async def request_referral(self, session: Session, job_id: uuid.UUID) -> ReferralRequest:
        return await self.referrals(lambda s: s.create(session, "bearer-token", job_id, True))

    async def transition(
        self, session: Session, request_id: uuid.UUID, target: ReferralStatus
    ) -> ReferralRequest:
        return await self.referrals(lambda s: s.transition(session, request_id, target))

    async def set_referral_status(
        self,
        request_id: uuid.UUID,
        status: ReferralStatus,
        *,
        owning_referrer: uuid.UUID | None = None,
    ) -> None:
        """Put a row straight into ``status`` (test setup only; writes no history)."""
        async with self.sessionmaker() as db:
            row = await db.get(ReferralRequest, request_id)
            assert row is not None
            row.status = status
            if owning_referrer is not None:
                row.owning_referrer_account_id = owning_referrer
                row.forwarded_at = self.clock()
            await db.commit()

    async def referral_row(self, request_id: uuid.UUID) -> ReferralRequest:
        async with self.sessionmaker() as db:
            row = await db.get(ReferralRequest, request_id)
            assert row is not None
            return row

    async def referral_rows(self) -> Sequence[ReferralRequest]:
        async with self.sessionmaker() as db:
            return (await db.scalars(select(ReferralRequest))).all()

    async def referral_history(
        self, request_id: uuid.UUID | None = None
    ) -> Sequence[ReferralRequestHistoryEntry]:
        query = select(ReferralRequestHistoryEntry).order_by(ReferralRequestHistoryEntry.id)
        if request_id is not None:
            query = query.where(ReferralRequestHistoryEntry.request_id == request_id)
        async with self.sessionmaker() as db:
            return (await db.scalars(query)).all()

    def sweep(
        self,
        *,
        enqueue: Enqueue | None = None,
        batch_size: int = 100,
        nudge_max_attempts: int = 5,
        placement_retry: timedelta = timedelta(seconds=300),
    ) -> SweepService:
        return SweepService(
            self.sessionmaker,
            self.clock,
            self.thresholds,
            batch_size,
            enqueue or self.queue.enqueue,
            nudge_max_attempts=nudge_max_attempts,
            placement_retry=placement_retry,
        )

    def handler(
        self, *, notifier: NudgeNotifier | None = None, nudge_max_attempts: int = 5
    ) -> WorkHandler:
        return WorkHandler(
            self.sessionmaker,
            self.jobs,
            self.identity,
            notifier or self.notifier,
            PlacementService(self.sessionmaker, self.candidates, self.clock),
            self.clock,
            nudge_max_attempts=nudge_max_attempts,
        )

    async def drain(self, handler: WorkHandler | None = None) -> int:
        """Run every recorded queue item through the worker handler, in order."""
        handler = handler or self.handler()
        items, self.queue.items = self.queue.items, []
        for item in items:
            await handler.handle(item)
        return len(items)


@pytest.fixture
def env(sessionmaker: async_sessionmaker[AsyncSession]) -> Env:
    return Env(sessionmaker)


@dataclass
class Api:
    """The FastAPI app over the real database with fake peers."""

    app: FastAPI
    client: AsyncClient
    env: Env

    def sign_in(self, role: Role, account_id: uuid.UUID | None = None) -> dict[str, str]:
        token, _ = self.env.identity.sign_in(role, account_id)
        return {"Authorization": f"Bearer {token}"}

    def session(self, headers: dict[str, str]) -> Session:
        found = self.env.identity.sessions[headers["Authorization"].removeprefix("Bearer ")]
        assert isinstance(found, Session)
        return found


def build_api_app(env: Env) -> FastAPI:
    app = create_app()
    app.state.identity_client = env.identity
    app.state.job_client = env.jobs
    app.state.candidate_client = env.candidates
    app.state.queue = env.queue
    app.state.email_engine = env.email_engine()

    async def session() -> AsyncIterator[AsyncSession]:
        async with env.sessionmaker() as db:
            yield db

    app.dependency_overrides[get_session] = session
    app.dependency_overrides[get_clock] = lambda: env.clock
    return app


@pytest.fixture
async def api(env: Env) -> AsyncIterator[Api]:
    app = build_api_app(env)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield Api(app, client, env)
