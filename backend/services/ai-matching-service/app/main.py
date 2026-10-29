from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.router import api_router
from app.clients.candidate import HttpStatusCallbackClient
from app.core.config import get_settings
from app.db.session import get_sessionmaker
from app.services.model_client import build_model_client
from app.services.queue import build_queue
from app.services.text_extraction import TesseractOcr
from app.worker.parse_worker import ParseWorker


def create_app() -> FastAPI:
    settings = get_settings()
    # Background_Queue_Interface and Model_Client_Interface, selected by
    # QUEUE_KIND and MODEL_CLIENT_KIND; unknown kinds fail startup.
    queue = build_queue(settings)
    model = build_model_client(settings)
    candidate_client = HttpStatusCallbackClient(
        base_url=settings.candidate_service_base_url,
        timeout_seconds=settings.candidate_client_timeout_seconds,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        # With the local queue the worker runs in this process; with SQS it will
        # run as its own task (infra-baseline).
        worker = ParseWorker(
            sessions=get_sessionmaker(),
            candidate=candidate_client,
            model=model,
            ocr=TesseractOcr(),
            ocr_threshold=settings.ocr_threshold,
        )
        await queue.start(worker.handle)
        yield
        await queue.stop()
        await candidate_client.aclose()

    application = FastAPI(
        title="AI Matching Service",
        version="0.1.0",
        debug=settings.app_env == "dev",
        lifespan=lifespan,
    )
    application.state.queue = queue
    application.include_router(api_router)
    return application


app = create_app()
