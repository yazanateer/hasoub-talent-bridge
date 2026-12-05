"""The one place that sends an HTTP request to a Provider (external-job-feed Requirement 4).

Adapters receive a ``SafeFetcher`` and never open a client of their own, so the
URL and politeness rules cannot be bypassed by a new Adapter (design: Safe
fetching). One ``HttpSafeFetcher`` serves one Source in one Ingestion_Run; its
request counter is the per-Source cap (4.5).

Rules, in order, for every request and every redirect hop:

- the URL is ``http``/``https``, has a host and no credentials (4.2);
- the host, and every address it resolves to, is public (4.3);
- a redirect keeps the scheme, is re-checked, and at most ``max_redirects`` are
  followed (4.4);
- one request per Provider host at a time, a timeout, a response-size cap, and
  the configured User-Agent (4.5, 4.6);
- timeout, connection error and 5xx are retried at most twice with a growing wait
  (7.5); 429/503 with ``Retry-After`` wait inside the per-Source time budget, else
  ``RateLimited`` (4.7); 401/403 and login or bot-check pages raise
  ``AccessDenied`` and are never retried (4.8).

It lives in ``app/clients`` because it is this service's outbound HTTP to external
APIs (structure.md). The resolver, transport, sleep and wall clock are injected, so tests need no
network and no real waiting. Every bound is finite, so a fetch always ends (NFR 2.2).
"""

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from typing import NamedTuple, Protocol
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from app.services.external_source_rules import is_public_address, url_shape_error

IpAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
Resolver = Callable[[str], Awaitable[list[IpAddress]]]
Sleep = Callable[[float], Awaitable[None]]

# Growing waits between retries of a timeout, connection error or 5xx (7.5).
RETRY_WAITS_SECONDS = (1.0, 2.0)
_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
# Markers of a login or bot-check page (4.8). Matched case-insensitively in the first
# part of an HTML body or in the final URL's path.
_CHALLENGE_MARKERS = (
    "captcha",
    "cf-chl",
    "challenge-platform",
    "attention required",
    "are you a robot",
    "verify you are human",
)
_LOGIN_PATH_MARKERS = ("/login", "/signin", "/sign-in", "/sso", "/auth/")


@dataclass(frozen=True)
class FetchLimits:
    timeout_seconds: float = 10.0
    max_response_bytes: int = 5_000_000
    max_requests_per_source: int = 20
    max_jobs_per_source: int = 2_000
    max_redirects: int = 3
    rate_limit_budget_seconds: float = 300.0


class SafeResponse(NamedTuple):
    status: int
    body: bytes
    final_url: str


class FetchError(Exception):
    """A fetch ended without a usable response. ``category`` is a fixed word and
    ``message`` a fixed sentence: neither carries a URL, body or address (7.3)."""

    category = "failed"
    message = "The provider could not be read."

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.message)
        self.message = message or self.message


class UrlBlocked(FetchError):
    """Refused by 4.2-4.4: not http(s), credentials, a non-public address, a scheme change."""

    category = "blocked_url"
    message = "The URL is not allowed."


class RateLimited(FetchError):
    category = "rate_limited"
    message = "The provider asked to slow down for longer than the time budget."


class AccessDenied(FetchError):
    category = "access_denied"
    message = "The provider refused access."


class ResponseTooLarge(FetchError):
    category = "response_too_large"
    message = "The provider's response is larger than allowed."


class RequestLimitReached(FetchError):
    category = "request_limit"
    message = "The per-source request limit was reached."


class TooManyRedirects(FetchError):
    category = "too_many_redirects"
    message = "The provider redirected too many times."


class FetchFailed(FetchError):
    """Timeout, connection error, 5xx after the retries, or an unexpected status."""

    category = "failed"


class SafeFetcher(Protocol):
    async def get(self, url: str) -> SafeResponse: ...


class HostLock:
    """One outstanding request per Provider host at a time (4.6): a process-local
    ``asyncio.Lock`` per host, held for the request's duration. Share one instance
    across the fetchers of a run."""

    def __init__(self) -> None:
        self._locks: dict[str, asyncio.Lock] = {}

    def for_host(self, host: str) -> asyncio.Lock:
        return self._locks.setdefault(host.lower(), asyncio.Lock())


async def system_resolver(host: str) -> list[IpAddress]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    out: list[IpAddress] = []
    for info in infos:
        address = info[4][0]
        if isinstance(address, str):
            out.append(ipaddress.ip_address(address.split("%", 1)[0]))
    return out


def _retry_after_seconds(value: str | None, now_epoch: float) -> float | None:
    """``Retry-After`` as seconds: delta-seconds or an HTTP date; None when absent/bad."""
    if value is None:
        return None
    text = value.strip()
    if text.isdigit():
        return float(text)
    try:
        when = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    return max(0.0, when.timestamp() - now_epoch)


def _looks_like_challenge(response: httpx.Response, body: bytes) -> bool:
    path = urlsplit(str(response.url)).path.lower()
    if any(marker in path for marker in _LOGIN_PATH_MARKERS):
        return True
    if "html" not in response.headers.get("content-type", "").lower():
        return False
    head = body[:20_000].decode("utf-8", "ignore").lower()
    return any(marker in head for marker in _CHALLENGE_MARKERS)


class HttpSafeFetcher:
    def __init__(
        self,
        limits: FetchLimits,
        user_agent: str,
        *,
        host_lock: HostLock | None = None,
        resolver: Resolver = system_resolver,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Sleep = asyncio.sleep,
        wall_clock: Callable[[], float] | None = None,
    ) -> None:
        import time

        self._limits = limits
        self._user_agent = user_agent
        self._host_lock = host_lock or HostLock()
        self._resolver = resolver
        self._transport = transport
        self._sleep = sleep
        self._wall_clock = wall_clock or time.time
        self._requests = 0
        self._waited = 0.0

    @property
    def requests_made(self) -> int:
        return self._requests

    async def check_url(self, url: str) -> None:
        """Raise ``UrlBlocked`` unless ``url`` passes 4.2 and every address it resolves
        to is public (4.3)."""
        if url_shape_error(url) is not None:
            raise UrlBlocked()
        host = urlsplit(url).hostname or ""
        try:
            literal = ipaddress.ip_address(host)
        except ValueError:
            literal = None
        if literal is not None:
            addresses = [literal]
        else:
            if host.lower() == "localhost" or host.lower().endswith(".localhost"):
                raise UrlBlocked()
            try:
                addresses = await self._resolver(host)
            except OSError as exc:
                raise FetchFailed("The provider's host could not be resolved.") from exc
        if not addresses or not all(is_public_address(a) for a in addresses):
            raise UrlBlocked()

    async def get(self, url: str) -> SafeResponse:
        """GET ``url`` under every rule above. Returns 2xx and non-refusal 4xx answers
        (for example 404); raises a ``FetchError`` otherwise."""
        await self.check_url(url)
        current = url
        hops = 0
        failures = 0
        async with httpx.AsyncClient(
            transport=self._transport,
            timeout=self._limits.timeout_seconds,
            follow_redirects=False,
            headers={"User-Agent": self._user_agent, "Accept": "application/json, text/html"},
            trust_env=False,
        ) as client:
            while True:
                try:
                    response, body = await self._send(client, current)
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    failures = await self._retry_or_fail(failures, exc)
                    continue
                status = response.status_code
                if status in _REDIRECT_STATUSES:
                    location = response.headers.get("location")
                    if not location:
                        raise FetchFailed("The provider sent a redirect without a target.")
                    target = urljoin(current, location)
                    if urlsplit(target).scheme.lower() != urlsplit(current).scheme.lower():
                        raise UrlBlocked()
                    hops += 1
                    if hops > self._limits.max_redirects:
                        raise TooManyRedirects()
                    await self.check_url(target)
                    current = target
                    continue
                if status in (401, 403):
                    raise AccessDenied()
                if status in (429, 503):
                    wait = _retry_after_seconds(
                        response.headers.get("retry-after"), self._wall_clock()
                    )
                    if wait is None:
                        if status == 503:
                            failures = await self._retry_or_fail(failures, None)
                            continue
                        raise RateLimited()
                    if self._waited + wait > self._limits.rate_limit_budget_seconds:
                        raise RateLimited()
                    self._waited += wait
                    await self._sleep(wait)
                    continue
                if status >= 500:
                    failures = await self._retry_or_fail(failures, None)
                    continue
                if 200 <= status < 300 and _looks_like_challenge(response, body):
                    raise AccessDenied()
                if 300 <= status < 400:
                    raise FetchFailed("The provider answered with an unexpected redirect.")
                return SafeResponse(status, body, current)

    async def _send(self, client: httpx.AsyncClient, url: str) -> tuple[httpx.Response, bytes]:
        if self._requests >= self._limits.max_requests_per_source:
            raise RequestLimitReached()
        self._requests += 1
        host = urlsplit(url).hostname or ""
        async with (
            self._host_lock.for_host(host),
            client.stream("GET", url) as response,
        ):
            declared = response.headers.get("content-length")
            if declared and declared.isdigit() and int(declared) > self._limits.max_response_bytes:
                raise ResponseTooLarge()
            chunks: list[bytes] = []
            size = 0
            async for chunk in response.aiter_bytes():
                size += len(chunk)
                if size > self._limits.max_response_bytes:
                    raise ResponseTooLarge()
                chunks.append(chunk)
            return response, b"".join(chunks)

    async def _retry_or_fail(self, failures: int, cause: BaseException | None) -> int:
        if failures >= len(RETRY_WAITS_SECONDS):
            if isinstance(cause, httpx.TimeoutException):
                raise FetchFailed("The provider did not answer in time.") from cause
            raise FetchFailed("The provider could not be reached.") from cause
        await self._sleep(RETRY_WAITS_SECONDS[failures])
        return failures + 1


async def robots_allowed(fetcher: SafeFetcher, page_url: str, user_agent: str) -> bool:
    """Whether robots.txt of ``page_url``'s host allows reading it (4.9).

    A missing robots.txt (any 4xx but 401/403) allows; a refusal or a server error
    raises through ``fetcher`` and the Source is not read.
    """
    parts = urlsplit(page_url)
    robots_url = f"{parts.scheme}://{parts.netloc}/robots.txt"
    response = await fetcher.get(robots_url)
    if response.status >= 400:
        return True
    parser = RobotFileParser()
    parser.parse(response.body.decode("utf-8", "ignore").splitlines())
    return parser.can_fetch(user_agent, page_url)
