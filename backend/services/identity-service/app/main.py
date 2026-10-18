from fastapi import FastAPI

from app.api.errors import register_error_handlers
from app.api.router import api_router
from app.core.config import get_settings
from app.services.auth_provider import build_auth_provider
from app.services.notifications import LoggingTokenNotifier


def create_app() -> FastAPI:
    settings = get_settings()
    # Resolved once per process; an unknown AUTH_PROVIDER raises here, so the
    # service fails to start and no auth operation is reachable.
    auth_provider = build_auth_provider(settings)
    application = FastAPI(
        title="Identity Service",
        version="0.1.0",
        debug=settings.app_env == "dev",
    )
    application.state.auth_provider = auth_provider
    application.state.token_notifier = LoggingTokenNotifier(reveal_tokens=settings.app_env == "dev")
    register_error_handlers(application)
    application.include_router(api_router)
    return application


app = create_app()
