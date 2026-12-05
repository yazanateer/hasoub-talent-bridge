import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from shared.email.engine import DeliveryEngine
from shared.email.observability import LoggingDeliveryLogSink
from shared.email.senders import build_email_sender
from shared.email.templates import TemplateRenderer
from shared.observability.sentry import init_error_tracking

from app.adapters.registry import build_adapters
from app.api.errors import register_error_handlers
from app.api.router import api_router
from app.clients.ai_matching import build_normalization_client
from app.clients.candidate import HttpCandidateClient
from app.clients.identity import HttpIdentityClient
from app.clients.job_application_counts import (
    HttpJobApplicationCountSource,
    build_job_application_count_source,
)
from app.clients.referral_counts import HttpReferralCountSource, build_referral_count_source
from app.core.clock import utcnow
from app.core.config import check_settings, get_settings
from app.core.logging import install_access_log_filter
from app.core.rate_limit import RateLimiter
from app.db.session import get_sessionmaker
from app.services.email_delivery import SqlDeliveryStore
from app.services.expiry import ExpiryService
from app.services.expiry_trigger import build_expiry_trigger
from app.services.ingestion import IngestionService
from app.services.thread_email import EmailThreadNotifier
from app.services.thread_notifications import (
    LoggingThreadNotifier,
    ThreadNotificationPolicy,
    ThreadNotifier,
)
from app.worker.digest_dispatcher import DigestDispatcher


async def close_clients(state: Any) -> None:
    """Close the outbound clients ``create_app`` opened; the service and ``app.cli`` share it."""
    await state.identity_client.aclose()
    await state.candidate_client.aclose()
    if isinstance(state.referral_count_source, HttpReferralCountSource):
        await state.referral_count_source.aclose()
    if isinstance(state.job_application_count_source, HttpJobApplicationCountSource):
        await state.job_application_count_source.aclose()
    await state.normalization_client.aclose()


def create_app() -> FastAPI:
    settings = get_settings()
    # Error tracking only with SENTRY_DSN; reports carry no candidate data
    # (infra-baseline 1.3).
    init_error_tracking(
        service="job-service",
        release=settings.git_sha,
        dsn=settings.sentry_dsn,
        environment=settings.app_env,
    )
    # Unknown selectors, an interval above the maximum expiry delay, and the
    # placeholder internal keys outside dev all fail startup here.
    check_settings(settings)

    # Built once per process; tests substitute them via app.dependency_overrides,
    # so the service starts and its tests pass with no peer running (17.8).
    identity_client = HttpIdentityClient(
        base_url=settings.identity_service_base_url,
        timeout_seconds=settings.identity_client_timeout_seconds,
        internal_api_key=settings.identity_internal_api_key,
    )
    candidate_client = HttpCandidateClient(
        base_url=settings.candidate_service_base_url,
        timeout_seconds=settings.candidate_client_timeout_seconds,
    )
    job_application_count_source = build_job_application_count_source(settings)
    referral_count_source = build_referral_count_source(
        settings.referral_count_source_kind, settings
    )
    expiry_service = ExpiryService(
        get_sessionmaker(), utcnow, batch_size=settings.expiry_sweep_batch_size
    )
    expiry_trigger = build_expiry_trigger(settings)
    # external-job-feed: the one run function every trigger calls (5.2). No loop or
    # scheduler is started here (5.5).
    normalization_client = build_normalization_client(settings)
    ingestion_service = IngestionService(
        get_sessionmaker(),
        utcnow,
        settings,
        normalization_client,
        build_adapters(fixtures_dir=settings.external_job_fixtures_dir),
        app_env=settings.app_env,
    )
    # threads: notification policy and batching, called after each Message commits.
    # THREAD_NOTIFIER=email sends through the shared Email_Capability (16.1).
    thread_notifier: ThreadNotifier = LoggingThreadNotifier()
    if settings.thread_notifier.strip().lower() == "email":
        thread_notifier = EmailThreadNotifier(
            engine=DeliveryEngine(
                sender=build_email_sender(settings),
                renderer=TemplateRenderer(),
                store=SqlDeliveryStore(get_sessionmaker()),
                log_sink=LoggingDeliveryLogSink(),
                max_attempts=settings.email_max_attempts,
                dedup_window_seconds=settings.email_dedup_window_seconds,
            ),
            identity=identity_client,
        )
    thread_notifications = ThreadNotificationPolicy(
        sessionmaker=get_sessionmaker(),
        identity=identity_client,
        notifier=thread_notifier,
        window=settings.thread_window,
        link_base_url=settings.thread_link_base_url,
    )
    digest_dispatcher = DigestDispatcher(thread_notifications.dispatch_due)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await expiry_trigger.start(expiry_service.run_once)
        await digest_dispatcher.start()
        yield
        await digest_dispatcher.stop()
        await expiry_trigger.stop()
        await close_clients(application.state)

    application = FastAPI(
        title="Job Service",
        version="0.1.0",
        debug=settings.app_env == "dev",
        lifespan=lifespan,
    )
    application.state.identity_client = identity_client
    application.state.candidate_client = candidate_client
    application.state.referral_count_source = referral_count_source
    application.state.job_application_count_source = job_application_count_source
    application.state.expiry_service = expiry_service
    application.state.expiry_trigger = expiry_trigger
    application.state.normalization_client = normalization_client
    application.state.ingestion_service = ingestion_service
    application.state.thread_notifications = thread_notifications
    application.state.thread_after_commit = thread_notifications.on_message
    application.state.digest_dispatcher = digest_dispatcher
    application.state.public_rate_limiter = RateLimiter(settings.public_jobs_rate_limit_per_minute)
    install_access_log_filter()
    register_error_handlers(application)
    application.include_router(api_router)
    return application


# Uvicorn configures only its own loggers. Without a root handler the app's INFO
# records (dev verification/reset tokens, the console email sink, worker
# activity) are silently dropped. No-op when logging is already configured.
logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(name)s: %(message)s")
app = create_app()
