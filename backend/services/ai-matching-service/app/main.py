import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from shared.observability.sentry import init_error_tracking

from app.api.errors import register_error_handlers
from app.api.router import api_router
from app.clients.candidate import HttpStatusCallbackClient
from app.clients.candidate_profiles import HttpCandidateProfileClient
from app.clients.identity import HttpIdentityClient
from app.clients.jobs import build_job_client
from app.clients.notes import build_notes_client
from app.core.config import get_settings
from app.db.session import get_sessionmaker
from app.services.embeddings import build_embedding_client
from app.services.invocations import LoggedEmbeddingClient, LoggedModelClient, SqlInvocationSink
from app.services.model_client import build_model_client
from app.services.queue import build_queue
from app.services.tasks import MatchTaskService
from app.services.text_extraction import TesseractOcr
from app.wiring import MatchingPeers, assistant_sources, job_alert_run, worker_services
from app.worker.job_alert_dispatcher import JobAlertDispatcher
from app.worker.match_worker import MatchWorker
from app.worker.parse_worker import ParseWorker
from app.worker.reconciler import Reconciler


async def _no_tick() -> None:
    return None


async def start_in_process_consumers(state: Any) -> bool:
    """Start both queue consumers when this process consumes (the local queue).

    With SQS the Worker (python -m app.worker) consumes and this process only
    sends (infra-baseline 2.4). True when the consumers were started here.
    """
    if not state.queue.consumes_in_process:
        return False
    await state.queue.start(state.parse_worker.handle)
    await state.match_queue.start(state.match_worker.handle)
    return True


def create_app() -> FastAPI:
    settings = get_settings()
    # Error tracking only with SENTRY_DSN; reports carry no candidate data
    # (infra-baseline 1.3).
    init_error_tracking(
        service="ai-matching-service",
        release=settings.git_sha,
        dsn=settings.sentry_dsn,
        environment=settings.app_env,
    )
    # Background_Queue_Interface and Model_Client_Interface, selected by
    # QUEUE_KIND and MODEL_CLIENT_KIND; unknown kinds fail startup.
    queue = build_queue(settings)
    # Match tasks have their own queue: a queue delivers to one handler.
    match_queue = build_queue(settings, match=True)
    model = build_model_client(settings)
    candidate_client = HttpStatusCallbackClient(
        base_url=settings.candidate_service_base_url,
        timeout_seconds=settings.candidate_client_timeout_seconds,
        internal_key=settings.internal_service_key,
    )
    # Resolves the caller's session for the matching, guidance and search routes.
    identity_client = HttpIdentityClient(
        base_url=settings.identity_service_base_url,
        timeout_seconds=settings.identity_client_timeout_seconds,
        internal_api_key=settings.identity_internal_api_key,
    )
    # The inputs of matching: confirmed profiles, AI-usable notes and open jobs,
    # each from the service that owns them. Unknown kinds fail startup (8.6).
    profiles = HttpCandidateProfileClient(
        base_url=settings.candidate_service_base_url,
        timeout_seconds=settings.candidate_client_timeout_seconds,
        internal_key=settings.internal_service_key,
    )
    notes = build_notes_client(settings)
    jobs = build_job_client(settings)
    # Every model and embedding call is guarded and logged, without its content.
    sink = SqlInvocationSink(lambda: get_sessionmaker()())
    peers = MatchingPeers(
        settings=settings,
        model=LoggedModelClient(model, sink),
        embeddings=LoggedEmbeddingClient(build_embedding_client(settings), sink),
        notes=notes,
        jobs=jobs,
        profiles=profiles,
        candidate=candidate_client,
        queue=match_queue,
    )
    # The Assistant reads other services as the Asker, with the Asker's token.
    sources = assistant_sources(settings)

    # The two queue handlers. With the local queue they run in this process; with
    # SQS the Worker (python -m app.worker) runs them, from this same app.
    parse_worker = ParseWorker(
        sessions=get_sessionmaker(),
        candidate=candidate_client,
        model=model,
        ocr=TesseractOcr(),
        ocr_threshold=settings.ocr_threshold,
    )
    match_worker = MatchWorker(
        sessions=get_sessionmaker(),
        services=lambda db: worker_services(db, peers),
        queue=match_queue,
        max_attempts=settings.match_max_attempts,
    )

    async def close_clients() -> None:
        await candidate_client.aclose()
        await identity_client.aclose()
        await profiles.aclose()
        await sources.aclose()
        for client in (notes, jobs):
            close = getattr(client, "aclose", None)
            if close is not None:
                await close()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        reconciler = Reconciler(
            sessions=get_sessionmaker(),
            tasks=lambda db: MatchTaskService(db, match_queue),
            profiles=profiles,
            notes=notes,
            jobs=jobs,
            interval_seconds=settings.match_reconcile_interval_seconds,
            max_attempts=settings.match_max_attempts,
        )
        # The daily Job_Alert run (job-alerts). Off by default: with
        # JOB_ALERTS_ENABLED=false nothing is built and the dispatcher never starts.
        alerts = (
            job_alert_run(settings, get_sessionmaker(), identity_client)
            if settings.job_alerts_enabled
            else None
        )
        dispatcher = JobAlertDispatcher(
            (
                (
                    lambda: alerts.tick(
                        timezone=settings.business_timezone, run_time=settings.job_alert_run_clock
                    )
                )
                if alerts is not None
                else _no_tick
            ),
            enabled=alerts is not None,
        )
        await start_in_process_consumers(application.state)
        # The first pass re-queues what a restart lost and finds what was missed
        # while the service was down; an interval of 0 turns the loop off.
        await reconciler.start()
        await dispatcher.start()
        yield
        await dispatcher.stop()
        await reconciler.stop()
        await match_queue.stop()
        await match_worker.stop()
        await queue.stop()
        await close_clients()

    application = FastAPI(
        title="AI Matching Service",
        version="0.1.0",
        debug=settings.app_env == "dev",
        lifespan=lifespan,
    )
    application.state.queue = queue
    application.state.match_queue = match_queue
    application.state.parse_worker = parse_worker
    application.state.match_worker = match_worker
    application.state.close_clients = close_clients
    application.state.identity_client = identity_client
    # The raw Model_Client_Interface for job Normalization (external-job-feed 10.7).
    application.state.model_client = model
    application.state.matching = peers
    application.state.assistant_sources = sources
    register_error_handlers(application)
    application.include_router(api_router)
    return application


# Uvicorn configures only its own loggers. Without a root handler the app's INFO
# records (dev verification/reset tokens, the console email sink, worker
# activity) are silently dropped. No-op when logging is already configured.
logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(name)s: %(message)s")
app = create_app()
