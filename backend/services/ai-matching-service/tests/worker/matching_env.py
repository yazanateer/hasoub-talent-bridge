"""The shared environment of the match worker and reconciler tests.

Everything real except the peers: the services run against the test database,
candidate-service and the job source are fakes, and the queue only records what
was sent, so a test decides when a message is handled.
"""

import uuid
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import BandThresholds
from app.models import CvGuidance, MatchResult, MatchTask, MatchTaskKind
from app.services.guidance import GuidanceService
from app.services.insights.community import CommunityStatsService
from app.services.invocations import LoggedModelClient
from app.services.matching import MatchService
from app.services.model_client import ExplanationDraft, GuidanceDraft, Lang, ProfileFacts
from app.services.queue import JobHandler, JobQueue
from app.services.scorer import Gap, ScoreBreakdown
from app.services.shortlist import ShortlistService
from app.services.tasks import MatchTaskService
from app.worker.match_worker import MatchWorker, WorkerServices
from app.worker.reconciler import Reconciler
from tests.fakes import FakeCandidateService, sessions_for
from tests.services.test_matching_service import CountingModel, _NullSink
from tests.services.test_matching_service import Env as MatchEnv

MAX_ATTEMPTS = 3


class RecordingQueue:
    """A queue that keeps the messages until the test hands them to the worker."""

    consumes_in_process = True

    def __init__(self) -> None:
        self.sent: list[uuid.UUID] = []

    async def enqueue(self, job_id: uuid.UUID) -> None:
        self.sent.append(job_id)

    async def start(self, handler: JobHandler) -> None:
        return None

    async def stop(self) -> None:
        return None


class ScriptedModel(CountingModel):
    """The counting stub with failures and a hook to look around mid-computation.

    ``fail`` (inherited) makes every explain raise; ``fail_explains`` makes only
    the next that many raise; ``fail_guides`` does the same for guide.
    """

    def __init__(self) -> None:
        super().__init__()
        self.fail_explains = 0
        self.fail_guides = 0
        self.explains = 0
        self.guides = 0
        self.on_explain: Callable[[], Awaitable[None]] | None = None

    async def explain(self, *, breakdown: ScoreBreakdown, language: Lang) -> ExplanationDraft:
        self.explains += 1
        if self.on_explain is not None:
            await self.on_explain()
        if self.fail_explains:
            self.fail_explains -= 1
            self.calls += 1
            raise RuntimeError("provider down")
        return await super().explain(breakdown=breakdown, language=language)

    async def guide(
        self, *, profile: ProfileFacts, gaps: Sequence[Gap], language: Lang
    ) -> list[GuidanceDraft]:
        self.guides += 1
        if self.fail_guides:
            self.fail_guides -= 1
            self.calls += 1
            raise RuntimeError("provider down")
        return await super().guide(profile=profile, gaps=gaps, language=language)


class WorkerEnv(MatchEnv):
    def __init__(self, db: AsyncSession, queue: JobQueue | None = None) -> None:
        super().__init__(db)
        bands = BandThresholds(recommended_min=70, possible_min=50)
        self.model: ScriptedModel = ScriptedModel()
        logged = LoggedModelClient(self.model, _NullSink())
        self.queue = RecordingQueue()
        self.task_service = MatchTaskService(db, queue or self.queue, clock=self._tick)
        self.owner = FakeCandidateService()
        self.service = MatchService(
            db,
            model=logged,
            notes=self.world.notes,
            bands=bands,
            tasks=self.task_service,
            clock=self._tick,
        )
        self.guidance = GuidanceService(db, model=logged, bands=bands, clock=self._tick)
        self.shortlist = ShortlistService(
            db, candidate=self.owner, tasks=self.task_service, clock=self._tick
        )
        self.community = CommunityStatsService(db, threshold=1, clock=self._tick)
        self.refreshes_handled = 0
        self.worker = self.new_worker(queue or self.queue)
        self.reconciler = self.new_reconciler()

    def new_worker(self, queue: JobQueue, retry_delay_seconds: float = 0) -> MatchWorker:
        services = WorkerServices(
            sync=self.sync,
            matches=self.service,
            guidance=self.guidance,
            shortlist=self.shortlist,
            tasks=self.task_service,
            community=self.community,
        )
        return MatchWorker(
            sessions=sessions_for(self.db),
            services=lambda _db: services,
            queue=queue,
            max_attempts=MAX_ATTEMPTS,
            retry_delay_seconds=retry_delay_seconds,
        )

    def new_reconciler(self, **overrides: Any) -> Reconciler:
        values: dict[str, Any] = {
            "sessions": sessions_for(self.db),
            "tasks": lambda _db: self.task_service,
            "profiles": self.world.profiles,
            "notes": self.world.notes,
            "jobs": self.jobs,
            "interval_seconds": 0,
            "max_attempts": MAX_ATTEMPTS,
            "clock": self._tick,
        }
        values.update(overrides)
        return Reconciler(**values)

    async def drain(self) -> int:
        """Hand every sent message to the worker, retries included.

        Returns how many match tasks were handled. The Community_Insights refreshes
        the worker schedules after them (skill-gap-insights 6.2) are handled too
        but not counted; ``refreshes_handled`` counts those.
        """
        handled = 0
        seen = 0
        while self.queue.sent:
            task_id = self.queue.sent.pop(0)
            refresh = await self._is_refresh(task_id)
            await self.worker.handle(task_id)
            if refresh:
                self.refreshes_handled += 1
            else:
                handled += 1
            seen += 1
            assert seen < 100, "the worker keeps re-queueing"
        return handled

    async def _is_refresh(self, task_id: uuid.UUID) -> bool:
        kind = await self.db.scalar(select(MatchTask.kind).where(MatchTask.id == task_id))
        return kind is MatchTaskKind.INSIGHTS_REFRESH

    async def match_messages(self) -> list[uuid.UUID]:
        """The sent messages that are not Community_Insights refreshes."""
        return [task_id for task_id in self.queue.sent if not await self._is_refresh(task_id)]

    async def score_all(self) -> None:
        """Compute every pair and guidance of what is synced so far."""
        for record_id in sorted(self.world.records):
            await self.task_service.schedule(
                kind=MatchTaskKind.CANDIDATE_CHANGED, record_id=record_id
            )
        await self.drain()

    async def task(self, task_id: uuid.UUID) -> MatchTask:
        task = await self.db.scalar(
            select(MatchTask)
            .where(MatchTask.id == task_id)
            .execution_options(populate_existing=True)
        )
        assert task is not None
        return task

    async def tasks_of(self, **where: Any) -> list[MatchTask]:
        query = select(MatchTask).order_by(MatchTask.created_at, MatchTask.id)
        for column, value in where.items():
            query = query.where(getattr(MatchTask, column) == value)
        return list((await self.db.scalars(query.execution_options(populate_existing=True))).all())

    async def result(self, record_id: str, job_id: str) -> MatchResult | None:
        return await self.db.scalar(
            select(MatchResult)
            .where(MatchResult.record_id == record_id, MatchResult.job_id == job_id)
            .execution_options(populate_existing=True)
        )

    async def guidance_row(self, record_id: str, job_id: str | None) -> CvGuidance | None:
        condition = CvGuidance.job_id.is_(None) if job_id is None else CvGuidance.job_id == job_id
        return await self.db.scalar(
            select(CvGuidance)
            .where(CvGuidance.record_id == record_id, condition)
            .execution_options(populate_existing=True)
        )

    def confirm_new_cv(self, record_id: str, version: str = "facts-v2") -> None:
        """The candidate confirmed a new CV version at the owner; no event sent."""
        self.world.records[record_id] = self.world.records[record_id].model_copy(
            update={"facts_version_id": version, "updated_at": self.now}
        )
