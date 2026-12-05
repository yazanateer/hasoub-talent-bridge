"""HL_Admin Ingestion_Runs: the list, one run with its Source_Runs, and the manual trigger
(external-job-feed Requirements 5.3, 5.4, 6.2-6.5, 7.9, 20.4).

The manual trigger is the only web request that starts a run (5.4). It takes the
ingestion advisory lock before it answers, so a second request while a run is in
progress gets a conflict naming that run (6.5); it then stores the run, answers
with its id at once and runs the work in the background (6.4), releasing the lock
when the work ends. With ``EXTERNAL_JOB_MANUAL_TRIGGER=false`` the trigger is not
found (6.3).
"""

import asyncio
import logging
import uuid
from collections.abc import Callable
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.enums import IngestionTrigger
from app.models.external_company import ExternalCompany
from app.models.external_source import ExternalSource
from app.models.ingestion_run import IngestionRun
from app.models.source_run import COUNT_COLUMNS, SourceRun
from app.schemas.external_jobs import (
    IngestionRunAcceptedOut,
    IngestionRunDetailOut,
    IngestionRunOut,
    ManualTriggerStateOut,
    SourceRunCounts,
    SourceRunOut,
)
from app.services.errors import Forbidden, IngestionInProgress, NotFound
from app.services.ingestion import IngestionRunResult
from app.services.run_lock import EXTERNAL_JOB_INGESTION_LOCK_KEY, acquire_lock, release_lock
from app.services.session import Role, Session

logger = logging.getLogger(__name__)

RUN_LIST_LIMIT = 50


class RunnableIngestion(Protocol):
    async def create_run(
        self, *, trigger: IngestionTrigger, actor_id: uuid.UUID | None
    ) -> uuid.UUID: ...

    async def run_external_job_ingestion(
        self,
        *,
        trigger: IngestionTrigger,
        actor_id: uuid.UUID | None,
        source_id: uuid.UUID | None = None,
        run_id: uuid.UUID | None = None,
    ) -> IngestionRunResult: ...


def _authorize(session: Session) -> None:
    if session.role is not Role.HL_ADMIN:
        raise Forbidden()


def _run_out(run: IngestionRun) -> IngestionRunOut:
    return IngestionRunOut(
        id=run.id,
        trigger=run.trigger,
        started_by=run.started_by,
        started_at=run.started_at,
        ended_at=run.ended_at,
        outcome=run.outcome,
    )


async def active_run_id(db: AsyncSession) -> uuid.UUID | None:
    """The newest run that has not ended."""
    return await db.scalar(
        select(IngestionRun.id)
        .where(IngestionRun.ended_at.is_(None))
        .order_by(IngestionRun.started_at.desc(), IngestionRun.id.desc())
        .limit(1)
    )


class IngestionRunReadService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def list_runs(self, *, session: Session) -> list[IngestionRunOut]:
        """Newest first (7.9)."""
        _authorize(session)
        runs = (
            await self._db.scalars(
                select(IngestionRun)
                .order_by(IngestionRun.started_at.desc(), IngestionRun.id.desc())
                .limit(RUN_LIST_LIMIT)
            )
        ).all()
        return [_run_out(r) for r in runs]

    async def read_run(self, *, session: Session, run_id: uuid.UUID) -> IngestionRunDetailOut:
        """One run with its Source_Runs, their counts and error words (7.9, 7.3)."""
        _authorize(session)
        run = await self._db.get(IngestionRun, run_id)
        if run is None:
            raise NotFound()
        rows = (
            await self._db.execute(
                select(SourceRun, ExternalSource, ExternalCompany)
                .join(ExternalSource, ExternalSource.id == SourceRun.external_source_id)
                .join(ExternalCompany, ExternalCompany.id == ExternalSource.external_company_id)
                .where(SourceRun.ingestion_run_id == run.id)
                .order_by(SourceRun.started_at, SourceRun.id)
            )
        ).all()
        return IngestionRunDetailOut(
            **_run_out(run).model_dump(),
            source_runs=[
                SourceRunOut(
                    id=source_run.id,
                    external_source_id=source.id,
                    external_company_id=company.id,
                    external_company=company.display_name,
                    provider=source.provider,
                    outcome=source_run.outcome,
                    started_at=source_run.started_at,
                    ended_at=source_run.ended_at,
                    counts=SourceRunCounts(
                        **{name: getattr(source_run, name) for name in COUNT_COLUMNS}
                    ),
                    error_category=source_run.error_category,
                    error_message=source_run.error_message,
                )
                for source_run, source, company in rows
            ],
        )

    async def trigger_state(self, *, session: Session, enabled: bool) -> ManualTriggerStateOut:
        """Whether the Frontend offers "Run now", and the run in progress (6.2, 6.3)."""
        _authorize(session)
        return ManualTriggerStateOut(enabled=enabled, active_run_id=await active_run_id(self._db))


class ManualIngestionTrigger:
    def __init__(
        self,
        *,
        enabled: bool,
        sessions: async_sessionmaker[AsyncSession],
        ingestion: RunnableIngestion,
        tasks: set[asyncio.Task[None]],
        lock_key: int = EXTERNAL_JOB_INGESTION_LOCK_KEY,
        on_done: Callable[[IngestionRunResult], None] | None = None,
    ) -> None:
        self._enabled = enabled
        self._sessions = sessions
        self._ingestion = ingestion
        self._tasks = tasks
        self._lock_key = lock_key
        self._on_done = on_done

    async def start(
        self, *, session: Session, source_id: uuid.UUID | None
    ) -> IngestionRunAcceptedOut:
        _authorize(session)
        if not self._enabled:
            raise NotFound()  # 6.3: as if the endpoint did not exist
        if source_id is not None:
            async with self._sessions() as db:
                source = await db.get(ExternalSource, source_id)
                if source is None or source.removed_at is not None:
                    raise NotFound()
        lock = await acquire_lock(self._sessions, self._lock_key)
        if lock is None:
            async with self._sessions() as db:
                active = await active_run_id(db)
            raise IngestionInProgress(str(active) if active else "unknown")
        try:
            run_id = await self._ingestion.create_run(
                trigger=IngestionTrigger.MANUAL, actor_id=session.account_id
            )
        except BaseException:
            await release_lock(lock, self._lock_key)
            raise
        task = asyncio.create_task(self._work(lock, run_id, session.account_id, source_id))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return IngestionRunAcceptedOut(run_id=run_id)

    async def _work(
        self,
        lock: AsyncSession,
        run_id: uuid.UUID,
        actor_id: uuid.UUID,
        source_id: uuid.UUID | None,
    ) -> None:
        try:
            result = await self._ingestion.run_external_job_ingestion(
                trigger=IngestionTrigger.MANUAL,
                actor_id=actor_id,
                source_id=source_id,
                run_id=run_id,
            )
            if self._on_done is not None:
                self._on_done(result)
        except Exception:
            logger.exception("manual ingestion run %s failed", run_id)
        finally:
            await release_lock(lock, self._lock_key)
