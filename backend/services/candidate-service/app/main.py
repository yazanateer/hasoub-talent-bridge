from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.errors import register_error_handlers
from app.api.router import api_router
from app.clients.identity import HttpIdentityClient
from app.core.config import get_settings
from app.services.notifications import build_notifier


def create_app() -> FastAPI:
    settings = get_settings()
    identity_client = HttpIdentityClient(
        base_url=settings.identity_service_base_url,
        timeout_seconds=settings.identity_client_timeout_seconds,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await identity_client.aclose()

    application = FastAPI(
        title="Candidate Service",
        version="0.1.0",
        debug=settings.app_env == "dev",
        lifespan=lifespan,
    )
    application.state.identity_client = identity_client
    # Resolved once per process; an unknown NOTIFIER fails startup.
    application.state.notifier = build_notifier(settings)
    register_error_handlers(application)
    application.include_router(api_router)
    return application


app = create_app()
