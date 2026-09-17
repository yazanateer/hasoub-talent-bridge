from fastapi import FastAPI

from app.api.router import api_router
from app.core.config import get_settings


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(
        title="Hasoub Talent Bridge API",
        version="0.1.0",
        debug=settings.app_env == "dev",
    )
    application.include_router(api_router, prefix="/api")
    return application


app = create_app()
