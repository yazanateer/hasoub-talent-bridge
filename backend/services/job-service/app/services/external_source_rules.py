"""Source configuration rules: identifiers and URLs by Provider (external-job-feed 1.7,
2.6, 4.2). Pure: no I/O, no DNS. The address check of a resolved host runs at read
time in ``safe_fetch``; here only the shape and literal addresses are checked.
"""

import ipaddress
import re
from urllib.parse import urlsplit

from app.models.enums import Provider

SOURCE_IDENTIFIER_FIELD = "source_identifier"
URL_MAX = 2048
# A board token or company slug: the Adapter sends it as data, never as a host (4.1).
_TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")
_FIXTURE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_TOKEN_PROVIDERS = frozenset(
    {Provider.GREENHOUSE, Provider.LEVER, Provider.ASHBY, Provider.WORKABLE}
)


def url_shape_error(url: str) -> str | None:
    """Why ``url`` breaks Requirement 4.2, or None: http(s), a host, no credentials."""
    if not url or len(url) > URL_MAX:
        return "The URL is empty or too long."
    if any(ch.isspace() or ord(ch) < 32 for ch in url):
        return "The URL must not contain whitespace or control characters."
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError:
        return "The URL is not valid."
    if parts.scheme.lower() not in ("http", "https"):
        return "The URL must use http or https."
    if not parts.hostname:
        return "The URL must include a host."
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        return "The URL must not contain credentials."
    return None


def is_public_address(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """True only for a globally routable unicast address (4.3)."""
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        return is_public_address(address.ipv4_mapped)
    return address.is_global and not (
        address.is_multicast
        or address.is_loopback
        or address.is_link_local
        or address.is_private
        or address.is_reserved
        or address.is_unspecified
    )


def literal_address_error(url: str) -> str | None:
    """Refuse a URL whose host is a literal non-public address (4.3)."""
    host = urlsplit(url).hostname or ""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        if host.lower() == "localhost" or host.lower().endswith(".localhost"):
            return "The URL must point to a public address."
        return None
    return None if is_public_address(address) else "The URL must point to a public address."


def source_identifier_error(provider: Provider, identifier: str) -> str | None:
    """Why ``identifier`` is not valid for ``provider``, or None (1.7, 2.6)."""
    if provider in _TOKEN_PROVIDERS:
        if not _TOKEN_RE.fullmatch(identifier):
            return "The source identifier must be the board name: letters, digits, . _ or -."
        return None
    if provider is Provider.STRUCTURED_PAGE:
        # Exactly one page URL (2.6): one absolute URL, nothing else.
        return url_shape_error(identifier) or literal_address_error(identifier)
    if provider is Provider.FIXTURE:
        if not _FIXTURE_RE.fullmatch(identifier):
            return "The fixture name must be lower-case letters, digits, _ or -."
        return None
    return "This provider is not supported."  # pragma: no cover - every Provider is above


DEV_APP_ENV = "dev"


def provider_error(provider: Provider, app_env: str) -> str | None:
    """``fixture`` is accepted only while APP_ENV is dev (2.7): at create, edit and read."""
    if provider is Provider.FIXTURE and app_env != DEV_APP_ENV:
        return "The fixture provider is available only in development."
    return None
