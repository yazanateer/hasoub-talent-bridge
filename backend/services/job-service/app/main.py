from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.errors import register_error_handlers
from app.api.router import api_router
from app.clients.candidate import HttpCandidateClient
from app.clients.identity import HttpIdentityClient
from app.clients.referral_counts import HttpReferralCountSource, build_referral_count_source
from app.core.clock import utcnow
from app.core.config import check_settings, get_settings
from app.db.session import get_sessionmaker
from app.services.expiry import ExpiryService
from app.services.expiry_trigger import build_expiry_trigger


def create_app() -> FastAPI:
    settings = get_settings()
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
    referral_count_source = build_referral_count_source(
        settings.referral_count_source_kind, settings
    )
    expiry_service = ExpiryService(
        get_sessionmaker(), utcnow, batch_size=settings.expiry_sweep_batch_size
    )
    expiry_trigger = build_expiry_trigger(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await expiry_trigger.start(expiry_service.run_once)
        yield
        await expiry_trigger.stop()
        await identity_client.aclose()
        await candidate_client.aclose()
        if isinstance(referral_count_source, HttpReferralCountSource):
            await referral_count_source.aclose()

    application = FastAPI(
        title="Job Service",
        version="0.1.0",
        debug=settings.app_env == "dev",
        lifespan=lifespan,
    )
    application.state.identity_client = identity_client
    application.state.candidate_client = candidate_client
    application.state.referral_count_source = referral_count_source
    application.state.expiry_service = expiry_service
    application.state.expiry_trigger = expiry_trigger
    register_error_handlers(application)
    application.include_router(api_router)
    return application


app = create_app()
