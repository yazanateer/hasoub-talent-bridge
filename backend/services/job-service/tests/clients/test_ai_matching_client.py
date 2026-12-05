"""The Normalization client (external-job-feed 7.2; Requirements 10.11, 22.1, 22.5).

A mock transport stands in for ai-matching-service; nothing else runs."""

import json
import uuid
from pathlib import Path

import httpx
import pytest

from app.clients.ai_matching import (
    NORMALIZE_PATH,
    HttpAiMatchingNormalizationClient,
    NormalizationInvalidResponseError,
    NormalizationUnavailableError,
    UnavailableNormalizationClient,
    build_normalization_client,
)
from app.core.config import Settings

BASE = "http://ai-matching.internal:8005"
KEY = "secret-normalization-key"
EXAMPLE = json.loads(
    (
        Path(__file__).resolve().parents[1]
        / "contract"
        / "fixtures"
        / "job_normalization.v1.response_examples.json"
    ).read_text(encoding="utf-8")
)[0]["response"]


def client(handler: httpx.MockTransport) -> HttpAiMatchingNormalizationClient:
    return HttpAiMatchingNormalizationClient(
        base_url=BASE, timeout_seconds=5, internal_api_key=KEY, transport=handler
    )


async def call(c: HttpAiMatchingNormalizationClient) -> object:
    return await c.normalize(
        external_job_version_id=uuid.UUID(int=1),
        title="Backend Engineer",
        location_text="Haifa",
        source_content="Backend Engineer\nFull-time.",
        language_hint=None,
    )


async def test_success_sends_one_version_with_the_key() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=EXAMPLE)

    result = await call(client(httpx.MockTransport(handler)))
    assert result.title.value == EXAMPLE["title"]["value"]  # type: ignore[attr-defined]
    assert seen[0].url.path == NORMALIZE_PATH
    assert seen[0].headers["x-internal-api-key"] == KEY
    assert set(json.loads(seen[0].content)) == {
        "external_job_version_id",
        "title",
        "location_text",
        "source_content",
        "language_hint",
    }


def _raise(exc: Exception) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        raise exc

    return httpx.MockTransport(handler)


@pytest.mark.parametrize(
    ("transport", "error"),
    [
        (_raise(httpx.ReadTimeout("t")), NormalizationUnavailableError),
        (_raise(httpx.ConnectError("refused")), NormalizationUnavailableError),
        (
            httpx.MockTransport(lambda r: httpx.Response(500, text=BASE)),
            NormalizationUnavailableError,
        ),
        (httpx.MockTransport(lambda r: httpx.Response(401)), NormalizationUnavailableError),
        (
            httpx.MockTransport(lambda r: httpx.Response(200, json={"title": KEY})),
            NormalizationInvalidResponseError,
        ),
        (
            httpx.MockTransport(lambda r: httpx.Response(200, text="not json")),
            NormalizationInvalidResponseError,
        ),
    ],
)
async def test_failures_raise_fixed_messages(
    transport: httpx.MockTransport, error: type[Exception]
) -> None:
    with pytest.raises(error) as raised:
        await call(client(transport))
    message = str(raised.value)
    assert "ai-matching.internal" not in message
    assert "8005" not in message
    assert KEY not in message


async def test_unavailable_kind_always_raises() -> None:
    with pytest.raises(NormalizationUnavailableError):
        await UnavailableNormalizationClient().normalize(
            external_job_version_id=uuid.UUID(int=1),
            title="t",
            location_text="",
            source_content="",
            language_hint=None,
        )


def test_factory_selects_by_kind() -> None:
    base = {"database_url": "postgresql+asyncpg://x:y@db/z"}
    http = Settings.model_validate({**base, "job_normalization_client_kind": "http"})
    assert isinstance(build_normalization_client(http), HttpAiMatchingNormalizationClient)
    none = Settings.model_validate({**base, "job_normalization_client_kind": "unavailable"})
    assert isinstance(build_normalization_client(none), UnavailableNormalizationClient)
