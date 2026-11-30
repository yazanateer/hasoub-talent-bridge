import logging

from fastapi import FastAPI
from shared.email.engine import DeliveryEngine
from shared.email.observability import LoggingDeliveryLogSink
from shared.email.senders import build_email_sender
from shared.email.templates import TemplateRenderer
from shared.observability.sentry import init_error_tracking

from app.api.errors import register_error_handlers
from app.api.router import api_router
from app.core.config import (
    Settings,
    check_internal_api_key,
    check_placeholder_credentials,
    get_settings,
)
from app.db.session import get_sessionmaker
from app.services.auth_provider import build_auth_provider
from app.services.auth_provider.google import build_google_provider
from app.services.email_delivery import SqlDeliveryStore
from app.services.notifications import EmailTokenNotifier, LoggingTokenNotifier, TokenNotifier
from app.services.referrer_notifications import (
    EmailReferrerNotifier,
    LoggingReferrerNotifier,
    ReferrerNotifier,
)

KNOWN_TOKEN_NOTIFIERS = ("logging", "email")


def build_notifiers(settings: Settings) -> tuple[TokenNotifier, ReferrerNotifier]:
    """Select the implementations named by TOKEN_NOTIFIER; an unknown value fails startup.

    The email sender is built (and EMAIL_SENDER validated) once per process
    either way, so a bad email configuration never waits for the first send.
    With ``email``, one DeliveryEngine serves the token and referrer-decision
    notifiers.
    """
    sender = build_email_sender(settings)
    name = settings.token_notifier.strip().lower()
    if name == "logging":
        return (
            LoggingTokenNotifier(reveal_tokens=settings.app_env == "dev"),
            LoggingReferrerNotifier(),
        )
    if name == "email":
        engine = DeliveryEngine(
            sender=sender,
            renderer=TemplateRenderer(),
            store=SqlDeliveryStore(get_sessionmaker()),
            log_sink=LoggingDeliveryLogSink(),
            max_attempts=settings.email_max_attempts,
            dedup_window_seconds=settings.email_dedup_window_seconds,
        )
        return (
            EmailTokenNotifier(engine, link_base_url=settings.email_link_base_url),
            EmailReferrerNotifier(
                engine, get_sessionmaker(), link_base_url=settings.email_link_base_url
            ),
        )
    raise ValueError(
        f"TOKEN_NOTIFIER={settings.token_notifier!r} is not known; "
        f"expected one of: {', '.join(KNOWN_TOKEN_NOTIFIERS)}"
    )


def build_token_notifier(settings: Settings) -> TokenNotifier:
    return build_notifiers(settings)[0]


def create_app() -> FastAPI:
    settings = get_settings()
    # Error tracking only with SENTRY_DSN; reports carry no candidate data
    # (infra-baseline 1.3).
    init_error_tracking(
        service="identity-service",
        release=settings.git_sha,
        dsn=settings.sentry_dsn,
        environment=settings.app_env,
    )
    # The placeholder internal API key is refused outside dev.
    check_internal_api_key(settings)
    # Every credential in use still holding its local example value is refused
    # outside dev, naming the setting (infra-baseline 2.12).
    check_placeholder_credentials(settings)
    # Resolved once per process; an unknown AUTH_PROVIDER raises here, so the
    # service fails to start and no auth operation is reachable.
    auth_provider = build_auth_provider(settings)
    application = FastAPI(
        title="Identity Service",
        version="0.1.0",
        debug=settings.app_env == "dev",
    )
    application.state.auth_provider = auth_provider
    # None while GOOGLE_SIGN_IN_ENABLED is false; a bad Google setting fails startup.
    application.state.google_provider = build_google_provider(settings)
    # Resolved once per process; an unknown TOKEN_NOTIFIER or EMAIL_SENDER fails startup.
    token_notifier, referrer_notifier = build_notifiers(settings)
    application.state.token_notifier = token_notifier
    application.state.referrer_notifier = referrer_notifier
    register_error_handlers(application)
    application.include_router(api_router)
    return application


# Uvicorn configures only its own loggers. Without a root handler the app's INFO
# records (dev verification/reset tokens, the console email sink, worker
# activity) are silently dropped. No-op when logging is already configured.
logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(name)s: %(message)s")
app = create_app()
