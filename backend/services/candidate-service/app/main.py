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

from app.api.errors import register_error_handlers
from app.api.router import api_router
from app.clients.ai_matching import HttpAiMatchingClient
from app.clients.application_activity import (
    HttpCandidateActivitySource,
    build_candidate_activity_source,
)
from app.clients.identity import HttpIdentityClient, ServiceRecipientResolver
from app.core.config import (
    check_internal_api_key,
    check_placeholder_credentials,
    check_thread_settings,
    get_settings,
)
from app.db.session import get_sessionmaker
from app.services.email_delivery import SqlDeliveryStore
from app.services.notifications import build_notifier
from app.services.object_storage import build_object_store
from app.services.reminder_trigger import build_reminder_trigger
from app.services.reminders import ReminderDispatcher, SqlReminderStore
from app.services.scheduling_notifications import build_scheduling_notifier
from app.services.thread_email import EmailThreadNotifier
from app.services.thread_hooks import CandidateThreadHooks
from app.services.thread_notifications import (
    LoggingThreadNotifier,
    ThreadNotificationPolicy,
    ThreadNotifier,
)
from app.worker.digest_dispatcher import DigestDispatcher


async def close_clients(state: Any) -> None:
    """Close the outbound clients ``create_app`` opened; the service and ``app.cli`` share it."""
    await state.identity_client.aclose()
    await state.ai_matching_client.aclose()
    if isinstance(state.candidate_activity_source, HttpCandidateActivitySource):
        await state.candidate_activity_source.aclose()


def create_app() -> FastAPI:
    settings = get_settings()
    # Error tracking only with SENTRY_DSN; reports carry no candidate data
    # (infra-baseline 1.3).
    init_error_tracking(
        service="candidate-service",
        release=settings.git_sha,
        dsn=settings.sentry_dsn,
        environment=settings.app_env,
    )
    # The placeholder internal API key is refused outside dev.
    check_internal_api_key(settings)
    # Every credential in use still holding its local example value is refused
    # outside dev, naming the setting (infra-baseline 2.12).
    check_placeholder_credentials(settings)
    # Thread settings: a missing or invalid value fails startup naming the setting.
    check_thread_settings(settings)
    identity_client = HttpIdentityClient(
        base_url=settings.identity_service_base_url,
        timeout_seconds=settings.identity_client_timeout_seconds,
        internal_api_key=settings.identity_internal_api_key,
    )
    ai_matching_client = HttpAiMatchingClient(
        base_url=settings.ai_matching_service_base_url,
        timeout_seconds=settings.ai_matching_client_timeout_seconds,
        internal_key=settings.internal_service_key,
    )

    # admin-dashboard-and-analytics: application activity for the inactive rule.
    candidate_activity_source = build_candidate_activity_source(settings)

    # Resolved once per process; an unknown NOTIFIER or EMAIL_SENDER fails startup.
    email_engine = DeliveryEngine(
        sender=build_email_sender(settings),
        renderer=TemplateRenderer(),
        store=SqlDeliveryStore(get_sessionmaker()),
        log_sink=LoggingDeliveryLogSink(),
        max_attempts=settings.email_max_attempts,
        dedup_window_seconds=settings.email_dedup_window_seconds,
    )
    # One-on-one scheduling: the same NOTIFIER selector and engine as the decline
    # notifier; recipients resolve through identity's internal contact lookup.
    scheduling_notifier = build_scheduling_notifier(
        settings, engine=email_engine, recipients=ServiceRecipientResolver(identity_client)
    )
    reminder_dispatcher = ReminderDispatcher(
        store=SqlReminderStore(get_sessionmaker()),
        notifier=scheduling_notifier,
        link_base_url=settings.email_link_base_url,
        batch_size=settings.reminder_batch_size,
    )
    # Selected by REMINDER_TRIGGER; an unknown value fails startup.
    reminder_trigger = build_reminder_trigger(settings)
    # threads: notification policy and batching, called after each Message commits.
    # The same NOTIFIER selector as the other notifiers: `email` sends through the
    # shared Email_Capability, `logging` logs ids only (16.1).
    thread_notifier: ThreadNotifier = (
        EmailThreadNotifier(engine=email_engine, identity=identity_client)
        if settings.notifier == "email"
        else LoggingThreadNotifier()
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
        await reminder_trigger.start(reminder_dispatcher.dispatch_due)
        await digest_dispatcher.start()
        yield
        await digest_dispatcher.stop()
        await reminder_trigger.stop()
        await close_clients(application.state)

    application = FastAPI(
        title="Candidate Service",
        version="0.1.0",
        debug=settings.app_env == "dev",
        lifespan=lifespan,
    )
    application.state.identity_client = identity_client
    application.state.ai_matching_client = ai_matching_client
    application.state.candidate_activity_source = candidate_activity_source
    application.state.email_engine = email_engine
    application.state.scheduling_notifier = scheduling_notifier
    application.state.reminder_dispatcher = reminder_dispatcher
    application.state.reminder_trigger = reminder_trigger
    application.state.notifier_factory = build_notifier(settings, email_engine=email_engine)
    # threads: timeline entries inside each write's transaction; audited HL reads.
    application.state.thread_hooks = CandidateThreadHooks(settings)
    application.state.thread_notifications = thread_notifications
    application.state.thread_after_commit = thread_notifications.on_message
    application.state.digest_dispatcher = digest_dispatcher
    # Object_Storage_Interface, selected by OBJECT_STORE_KIND; unknown kinds fail startup.
    application.state.object_store = build_object_store(settings)
    register_error_handlers(application)
    application.include_router(api_router)
    return application


# Uvicorn configures only its own loggers. Without a root handler the app's INFO
# records (dev verification/reset tokens, the console email sink, worker
# activity) are silently dropped. No-op when logging is already configured.
logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(name)s: %(message)s")
app = create_app()
