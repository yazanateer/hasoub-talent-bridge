import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Any

from fastapi import FastAPI
from shared.email.engine import DeliveryEngine
from shared.email.observability import LoggingDeliveryLogSink
from shared.email.senders import build_email_sender
from shared.email.templates import TemplateRenderer
from shared.observability.sentry import init_error_tracking

from app.api.errors import register_error_handlers
from app.api.router import api_router
from app.clients.candidate import HttpCandidateClient
from app.clients.identity import HttpIdentityClient
from app.clients.job import HttpJobClient
from app.core.clock import utcnow
from app.core.config import check_settings, get_settings
from app.db.session import get_sessionmaker
from app.services.email_delivery import SqlDeliveryStore
from app.services.notifications import build_notifier
from app.services.placement import PlacementService
from app.services.sweep import SweepService
from app.worker.handlers import WorkHandler
from app.worker.queue import build_queue
from app.worker.trigger import build_sweep_trigger


async def close_clients(state: Any) -> None:
    """Close the outbound clients ``create_app`` opened; the service and ``app.cli`` share it."""
    for client in (state.identity_client, state.job_client, state.candidate_client):
        await client.aclose()


def create_app() -> FastAPI:
    settings = get_settings()
    # Error tracking only with SENTRY_DSN; reports carry no candidate data
    # (infra-baseline 1.3).
    init_error_tracking(
        service="application-service",
        release=settings.git_sha,
        dsn=settings.sentry_dsn,
        environment=settings.app_env,
    )
    # Unknown selectors, invalid nudge thresholds and the placeholder internal
    # keys outside dev all fail startup here.
    check_settings(settings)

    # Built once per process; tests substitute them, so the service starts and
    # its tests pass with no peer running.
    identity_client = HttpIdentityClient(
        base_url=settings.identity_service_base_url,
        timeout_seconds=settings.identity_client_timeout_seconds,
        internal_api_key=settings.identity_internal_api_key,
    )
    job_client = HttpJobClient(
        base_url=settings.job_service_base_url,
        timeout_seconds=settings.job_client_timeout_seconds,
        internal_api_key=settings.job_internal_api_key,
    )
    candidate_client = HttpCandidateClient(
        base_url=settings.candidate_service_base_url,
        timeout_seconds=settings.candidate_client_timeout_seconds,
        internal_key=settings.candidate_internal_key,
    )

    # Resolved once per process; an unknown NOTIFIER or EMAIL_SENDER fails startup.
    sessionmaker = get_sessionmaker()
    email_engine = DeliveryEngine(
        sender=build_email_sender(settings),
        renderer=TemplateRenderer(),
        store=SqlDeliveryStore(sessionmaker),
        log_sink=LoggingDeliveryLogSink(),
        max_attempts=settings.email_max_attempts,
        dedup_window_seconds=settings.email_dedup_window_seconds,
    )
    notifier = build_notifier(settings, email_engine=email_engine)

    # Background work: selected by QUEUE_KIND and SWEEP_TRIGGER; nothing here
    # contacts AWS.
    queue = build_queue(settings)
    sweep_service = SweepService(
        sessionmaker,
        utcnow,
        settings.thresholds,
        settings.sweep_batch_size,
        queue.enqueue,
        nudge_max_attempts=settings.nudge_email_max_attempts,
        placement_retry=timedelta(seconds=settings.placement_retry_seconds),
    )
    work_handler = WorkHandler(
        sessionmaker,
        job_client,
        identity_client,
        notifier,
        PlacementService(sessionmaker, candidate_client, utcnow),
        utcnow,
        nudge_max_attempts=settings.nudge_email_max_attempts,
    )
    sweep_trigger = build_sweep_trigger(settings)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        # Read from app.state so a test can substitute any of them before startup.
        state = application.state
        # With SQS the Worker consumes (python -m app.worker); this process only sends.
        if state.queue.consumes_in_process:
            await state.queue.start(state.work_handler.handle)
        await state.sweep_trigger.start(state.sweep_service.run_once)
        yield
        await state.sweep_trigger.stop()
        await state.queue.stop()
        await close_clients(state)

    application = FastAPI(
        title="Application Service",
        version="0.1.0",
        debug=settings.app_env == "dev",
        lifespan=lifespan,
    )
    application.state.identity_client = identity_client
    application.state.job_client = job_client
    application.state.candidate_client = candidate_client
    application.state.email_engine = email_engine
    application.state.notifier = notifier
    application.state.queue = queue
    application.state.sweep_service = sweep_service
    application.state.work_handler = work_handler
    application.state.sweep_trigger = sweep_trigger
    register_error_handlers(application)
    application.include_router(api_router)
    return application


# Uvicorn configures only its own loggers. Without a root handler the app's INFO
# records (dev verification/reset tokens, the console email sink, worker
# activity) are silently dropped. No-op when logging is already configured.
logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(name)s: %(message)s")
app = create_app()
