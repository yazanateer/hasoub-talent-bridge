"""Error tracking for every Service, with Private_Candidate_Data kept out (infra-baseline 1.3).

A Service calls ``init_error_tracking`` once at start-up. Without a DSN (empty or
``disabled``, the local default) nothing is initialised and nothing is sent.

Two layers keep candidate data out of error reports (requirements 7.3, 7.4, 5.4,
NFR 1.3):

1. ``DATA_COLLECTION`` turns off every category the SDK would collect on its own:
   user identity, cookies, request headers and bodies, query parameters, model
   inputs and outputs, database query data, queue payloads and stack-frame
   variables.
2. ``scrub_event`` runs on every event before it leaves the process and removes
   what may still carry personal data: the request beyond its method and path,
   exception messages (the type and stack trace stay), log message arguments,
   breadcrumbs, the user, and extra data.

What stays: the Service, the release (the commit), the environment, the route, the
exception type and the stack trace without variables.
"""

from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit, urlunsplit

DISABLED = ("", "disabled", "off", "none")
REDACTED = "[redacted]"

DATA_COLLECTION: dict[str, Any] = {
    "user_info": False,
    "cookies": {"mode": "off"},
    "http_headers": {"request": {"mode": "off"}},
    "http_bodies": [],
    "url_query_params": {"mode": "off"},
    "gen_ai": {"inputs": False, "outputs": False},
    "database_query_data": False,
    "queues": False,
    "stack_frame_variables": False,
}

# The keys of a request that may stay; everything else (data, query_string,
# cookies, headers, env) is removed.
_REQUEST_KEYS = ("method", "url")
# Contexts that describe the runtime, not a person.
_CONTEXT_KEYS = ("runtime", "os", "trace")


def is_enabled(dsn: str | None) -> bool:
    return (dsn or "").strip().lower() not in DISABLED


def _path_only(url: str) -> str:
    """The URL without its query string or fragment."""
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def scrub_event(event: dict[str, Any], hint: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Remove from ``event`` everything that may carry personal data; returns it."""
    request = event.get("request")
    if isinstance(request, dict):
        kept = {key: request[key] for key in _REQUEST_KEYS if key in request}
        if isinstance(kept.get("url"), str):
            kept["url"] = _path_only(kept["url"])
        event["request"] = kept

    for value in (event.get("exception") or {}).get("values") or []:
        if isinstance(value, dict):
            if value.get("value"):
                value["value"] = REDACTED
            for frame in (value.get("stacktrace") or {}).get("frames") or []:
                if isinstance(frame, dict):
                    frame.pop("vars", None)

    logentry = event.get("logentry")
    if isinstance(logentry, dict):
        # The template stays (it is source code); the values put into it go.
        logentry.pop("params", None)
        logentry.pop("formatted", None)
    if isinstance(event.get("message"), str) and event["message"]:
        event["message"] = REDACTED

    contexts = event.get("contexts")
    if isinstance(contexts, dict):
        event["contexts"] = {key: contexts[key] for key in _CONTEXT_KEYS if key in contexts}

    for key in ("user", "extra", "breadcrumbs"):
        event.pop(key, None)
    return event


def init_error_tracking(
    *, service: str, release: str, dsn: str | None, environment: str, transport: Any = None
) -> bool:
    """Start error tracking for ``service``; False, and nothing started, without a DSN.

    ``transport`` replaces the network sender, for tests only.
    """
    if not is_enabled(dsn):
        return False
    import sentry_sdk

    sentry_sdk.init(
        dsn=(dsn or "").strip(),
        release=release or "local",
        environment=environment,
        server_name=service,
        data_collection=DATA_COLLECTION,  # type: ignore[arg-type]
        before_send=scrub_event,  # type: ignore[arg-type]
        before_breadcrumb=lambda crumb, hint: None,
        max_breadcrumbs=0,
        traces_sample_rate=0.0,
        send_client_reports=False,
        transport=transport,
    )
    sentry_sdk.set_tag("service", service)
    return True
