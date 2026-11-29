"""Error tracking in application-service (infra-baseline 1.3; 7.3, 7.4)."""

import functools
import json
import os
from collections.abc import Iterator

import pytest
import sentry_sdk
from httpx import ASGITransport, AsyncClient
from shared.observability import sentry as error_tracking
from shared.observability.testing import CapturingTransport, reset_error_tracking

from app import main
from app.core.config import get_settings

EMAIL = "dana.levi@example.org"


@pytest.fixture(autouse=True)
def _inactive_after(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    # create_app() needs these; the values are never used to connect.
    for name, value in (
        ("DATABASE_URL", "postgresql+asyncpg://check:check@localhost:5432/check"),
        ("FRONTEND_BASE_URL", "http://localhost:5173"),
    ):
        if not os.environ.get(name):
            monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    yield
    reset_error_tracking()
    get_settings.cache_clear()


def test_off_without_a_dsn(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SENTRY_DSN", "disabled")
    main.create_app()
    assert not sentry_sdk.get_client().is_active()


async def test_an_unhandled_error_is_reported_with_service_release_and_route(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    transport = CapturingTransport()
    monkeypatch.setenv("SENTRY_DSN", "https://public@o0.ingest.example.invalid/1")
    monkeypatch.setenv("GIT_SHA", "a1b2c3d")
    monkeypatch.setattr(
        main,
        "init_error_tracking",
        functools.partial(error_tracking.init_error_tracking, transport=transport),
    )
    app = main.create_app()

    @app.get("/__boom/{item_id}")
    async def boom(item_id: str, email: str) -> None:
        raise RuntimeError(f"failed for {email}")

    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
    ) as client:
        response = await client.get(f"/__boom/42?email={EMAIL}")
    sentry_sdk.get_client().flush()

    assert response.status_code == 500
    [event] = transport.events
    assert event["tags"]["service"] == "application-service"
    assert event["release"] == "a1b2c3d"
    assert "/__boom/{item_id}" in json.dumps(event)
    assert EMAIL not in json.dumps(event)
