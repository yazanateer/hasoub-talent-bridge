"""SafeFetcher (external-job-feed 3.3; Requirements 4.2-4.9, 7.5, 27.3).

A fake resolver and ``httpx.MockTransport``: no live request, no real waiting.
"""

import ipaddress
from collections.abc import Callable

import httpx
import pytest

from app.clients.safe_fetch import (
    AccessDenied,
    FetchFailed,
    FetchLimits,
    HostLock,
    HttpSafeFetcher,
    IpAddress,
    RateLimited,
    RequestLimitReached,
    ResponseTooLarge,
    TooManyRedirects,
    UrlBlocked,
    robots_allowed,
)

PUBLIC = "93.184.216.34"
DNS = {
    "boards.example.com": [PUBLIC],
    "careers.example.com": [PUBLIC],
    "sneaky.example.com": ["10.1.2.3"],
    "mixed.example.com": [PUBLIC, "127.0.0.1"],
}
UA = "HasoubTalentBridge-JobFeed/1.0 (+mailto:feed@example.org)"


async def fake_resolver(host: str) -> list[IpAddress]:
    return [ipaddress.ip_address(a) for a in DNS.get(host, [PUBLIC])]


class Sleeps:
    def __init__(self) -> None:
        self.waits: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.waits.append(seconds)


def fetcher(
    handler: Callable[[httpx.Request], httpx.Response],
    *,
    limits: FetchLimits | None = None,
    sleeps: Sleeps | None = None,
) -> tuple[HttpSafeFetcher, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    return (
        HttpSafeFetcher(
            limits or FetchLimits(),
            UA,
            host_lock=HostLock(),
            resolver=fake_resolver,
            transport=httpx.MockTransport(record),
            sleep=sleeps or Sleeps(),
            wall_clock=lambda: 1_700_000_000.0,
        ),
        seen,
    )


def ok(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"jobs": []})


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "file:///etc/passwd",
        "https://user:secret@boards.example.com/x",
        "http://127.0.0.1/x",
        "http://[::1]/x",
        "http://10.0.0.1/x",
        "http://192.168.1.10/x",
        "http://169.254.169.254/latest/meta-data",
        "http://224.0.0.1/x",
        "http://localhost/x",
        "https://sneaky.example.com/x",
        "https://mixed.example.com/x",
    ],
)
async def test_non_public_or_malformed_urls_are_blocked_before_any_request(url: str) -> None:
    f, seen = fetcher(ok)
    with pytest.raises(UrlBlocked):
        await f.get(url)
    assert seen == []


async def test_a_public_url_is_read_with_the_user_agent() -> None:
    f, seen = fetcher(ok)
    response = await f.get("https://boards.example.com/v1/boards/acme/jobs")
    assert response.status == 200
    assert seen[0].headers["user-agent"] == UA


async def test_redirect_chain_ending_at_a_private_address_is_blocked() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "boards.example.com":
            return httpx.Response(302, headers={"location": "https://careers.example.com/a"})
        return httpx.Response(302, headers={"location": "https://sneaky.example.com/b"})

    f, seen = fetcher(handler)
    with pytest.raises(UrlBlocked):
        await f.get("https://boards.example.com/start")
    assert [r.url.host for r in seen] == ["boards.example.com", "careers.example.com"]


async def test_redirect_to_another_scheme_is_refused() -> None:
    f, _ = fetcher(
        lambda r: httpx.Response(301, headers={"location": "http://boards.example.com/"})
    )
    with pytest.raises(UrlBlocked):
        await f.get("https://boards.example.com/start")


async def test_more_than_three_redirects_are_refused() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        n = int(request.url.path.strip("/") or 0)
        return httpx.Response(302, headers={"location": f"/{n + 1}"})

    f, seen = fetcher(handler)
    with pytest.raises(TooManyRedirects):
        await f.get("https://boards.example.com/0")
    assert len(seen) == 4  # the first request and three followed redirects


async def test_three_redirects_are_followed() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        n = int(request.url.path.strip("/") or 0)
        if n == 3:
            return httpx.Response(200, text="done")
        return httpx.Response(302, headers={"location": f"/{n + 1}"})

    f, _ = fetcher(handler)
    response = await f.get("https://boards.example.com/0")
    assert response.body == b"done"
    assert response.final_url.endswith("/3")


async def test_over_large_body_is_refused() -> None:
    f, _ = fetcher(
        lambda r: httpx.Response(200, content=b"x" * 2_000),
        limits=FetchLimits(max_response_bytes=1_000),
    )
    with pytest.raises(ResponseTooLarge):
        await f.get("https://boards.example.com/big")


async def test_timeout_is_retried_twice_with_growing_waits_then_fails() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    sleeps = Sleeps()
    f, seen = fetcher(handler, sleeps=sleeps)
    with pytest.raises(FetchFailed):
        await f.get("https://boards.example.com/slow")
    assert len(seen) == 3
    assert sleeps.waits == [1.0, 2.0]


async def test_a_5xx_then_success_is_retried() -> None:
    answers = iter([httpx.Response(502), httpx.Response(200, text="ok")])
    f, seen = fetcher(lambda r: next(answers))
    assert (await f.get("https://boards.example.com/x")).body == b"ok"
    assert len(seen) == 2


async def test_429_within_the_budget_waits_and_retries() -> None:
    answers = iter(
        [httpx.Response(429, headers={"retry-after": "30"}), httpx.Response(200, text="ok")]
    )
    sleeps = Sleeps()
    f, _ = fetcher(lambda r: next(answers), sleeps=sleeps)
    assert (await f.get("https://boards.example.com/x")).body == b"ok"
    assert sleeps.waits == [30.0]


async def test_429_beyond_the_budget_is_rate_limited_without_waiting() -> None:
    sleeps = Sleeps()
    f, seen = fetcher(
        lambda r: httpx.Response(429, headers={"retry-after": "600"}),
        sleeps=sleeps,
        limits=FetchLimits(rate_limit_budget_seconds=300),
    )
    with pytest.raises(RateLimited):
        await f.get("https://boards.example.com/x")
    assert sleeps.waits == []
    assert len(seen) == 1


async def test_429_without_retry_after_is_rate_limited() -> None:
    f, _ = fetcher(lambda r: httpx.Response(429))
    with pytest.raises(RateLimited):
        await f.get("https://boards.example.com/x")


@pytest.mark.parametrize("status", [401, 403])
async def test_refusals_are_access_denied_and_never_retried(status: int) -> None:
    f, seen = fetcher(lambda r: httpx.Response(status))
    with pytest.raises(AccessDenied):
        await f.get("https://boards.example.com/x")
    assert len(seen) == 1


async def test_bot_check_page_is_access_denied() -> None:
    page = "<html><title>Attention Required!</title><div class=cf-chl-widget></div></html>"
    f, _ = fetcher(lambda r: httpx.Response(200, text=page, headers={"content-type": "text/html"}))
    with pytest.raises(AccessDenied):
        await f.get("https://careers.example.com/jobs")


async def test_per_source_request_cap() -> None:
    f, seen = fetcher(ok, limits=FetchLimits(max_requests_per_source=2))
    await f.get("https://boards.example.com/a")
    await f.get("https://boards.example.com/b")
    with pytest.raises(RequestLimitReached):
        await f.get("https://boards.example.com/c")
    assert len(seen) == 2


async def test_error_messages_carry_no_url() -> None:
    f, _ = fetcher(lambda r: httpx.Response(403))
    with pytest.raises(AccessDenied) as raised:
        await f.get("https://boards.example.com/secret-path?token=abc")
    assert "boards.example.com" not in str(raised.value)
    assert "token" not in str(raised.value)


async def test_robots_allowed_disallowed_and_missing() -> None:
    def robots(body: str | None) -> Callable[[httpx.Request], httpx.Response]:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/robots.txt":
                return httpx.Response(404) if body is None else httpx.Response(200, text=body)
            return httpx.Response(200)

        return handler

    page = "https://careers.example.com/jobs"
    f, _ = fetcher(robots("User-agent: *\nAllow: /\n"))
    assert await robots_allowed(f, page, UA) is True
    f, _ = fetcher(robots("User-agent: *\nDisallow: /jobs\n"))
    assert await robots_allowed(f, page, UA) is False
    f, _ = fetcher(robots(None))
    assert await robots_allowed(f, page, UA) is True
