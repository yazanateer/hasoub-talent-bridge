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
from app.clients.identity import HttpIdentityClient
from app.core.config import get_settings
from app.db.session import get_sessionmaker
from app.services.email_delivery import SqlDeliveryStore
from app.services.notifications import build_notifier
from app.services.object_storage import build_object_store


def create_app() -> FastAPI:
    settings = get_settings()
    identity_client = HttpIdentityClient(
        base_url=settings.identity_service_base_url,
        timeout_seconds=settings.identity_client_timeout_seconds,
    )
    ai_matching_client = HttpAiMatchingClient(
        base_url=settings.ai_matching_service_base_url,
        timeout_seconds=settings.ai_matching_client_timeout_seconds,
        internal_key=settings.internal_service_key,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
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
    # Resolved once per process; an unknown NOTIFIER or EMAIL_SENDER fails startup.
    email_engine = DeliveryEngine(
        sender=build_email_sender(settings),
        renderer=TemplateRenderer(),
        store=SqlDeliveryStore(get_sessionmaker()),
        log_sink=LoggingDeliveryLogSink(),
        max_attempts=settings.email_max_attempts,
        dedup_window_seconds=settings.email_dedup_window_seconds,
    )
    application.state.notifier_factory = build_notifier(settings, email_engine=email_engine)
    # Object_Storage_Interface, selected by OBJECT_STORE_KIND; unknown kinds fail startup.
    application.state.object_store = build_object_store(settings)
    register_error_handlers(application)
    application.include_router(api_router)
    return application


app = create_app()
