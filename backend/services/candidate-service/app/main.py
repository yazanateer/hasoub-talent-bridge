from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from shared.email.engine import DeliveryEngine
from shared.email.observability import LoggingDeliveryLogSink
from shared.email.senders import build_email_sender
from shared.email.templates import TemplateRenderer

from app.api.errors import register_error_handlers
from app.api.router import api_router
from app.clients.ai_matching import HttpAiMatchingClient
from app.clients.identity import HttpIdentityClient, ServiceRecipientResolver
from app.core.config import check_internal_api_key, get_settings
from app.db.session import get_sessionmaker
from app.services.email_delivery import SqlDeliveryStore
from app.services.notifications import build_notifier
from app.services.object_storage import build_object_store
from app.services.reminder_trigger import build_reminder_trigger
from app.services.reminders import ReminderDispatcher, SqlReminderStore
from app.services.scheduling_notifications import build_scheduling_notifier


def create_app() -> FastAPI:
    settings = get_settings()
    # The placeholder internal API key is refused outside dev.
    check_internal_api_key(settings)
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

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await reminder_trigger.start(reminder_dispatcher.dispatch_due)
        yield
        await reminder_trigger.stop()
        await identity_client.aclose()
        await ai_matching_client.aclose()

    application = FastAPI(
        title="Candidate Service",
        version="0.1.0",
        debug=settings.app_env == "dev",
        lifespan=lifespan,
    )
    application.state.identity_client = identity_client
    application.state.ai_matching_client = ai_matching_client
    application.state.email_engine = email_engine
    application.state.scheduling_notifier = scheduling_notifier
    application.state.reminder_dispatcher = reminder_dispatcher
    application.state.reminder_trigger = reminder_trigger
    application.state.notifier_factory = build_notifier(settings, email_engine=email_engine)
    # Object_Storage_Interface, selected by OBJECT_STORE_KIND; unknown kinds fail startup.
    application.state.object_store = build_object_store(settings)
    register_error_handlers(application)
    application.include_router(api_router)
    return application


app = create_app()
