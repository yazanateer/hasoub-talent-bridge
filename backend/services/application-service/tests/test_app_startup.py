"""create_app(): starts with no peer running, refuses bad configuration, and
starts and stops the queue and the sweep trigger (8.12, 8.14, NFR 4.1, NFR 4.2)."""

import os
import uuid
from collections.abc import Iterator

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import ApplicationServiceConfigError, get_settings
from app.main import create_app
from app.services.notifications import EmailNudgeNotifier, LoggingNudgeNotifier
from app.services.sweep import SweepResult
from app.worker.queue import LocalQueue, WorkItem, WorkKind
from app.worker.trigger import (
    DisabledSweepTrigger,
    LocalIntervalSweepTrigger,
    ManualSweepTrigger,
)

DB = "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy"


@pytest.fixture
def configure(monkeypatch: pytest.MonkeyPatch) -> Iterator[pytest.MonkeyPatch]:
    original = os.environ.get("DATABASE_URL")
    monkeypatch.setenv("DATABASE_URL", DB)
    get_settings.cache_clear()
    yield monkeypatch
    # Drop this test's environment, then re-prime the settings cache the way
    # conftest left it, so later tests can still call create_app() when
    # DATABASE_URL is unset.
    monkeypatch.undo()
    monkeypatch.setenv("DATABASE_URL", original or DB)
    get_settings.cache_clear()
    get_settings()


def test_default_wiring(configure: pytest.MonkeyPatch) -> None:
    app = create_app()
    state = app.state
    assert isinstance(state.queue, LocalQueue)
    assert isinstance(state.sweep_trigger, LocalIntervalSweepTrigger)
    assert isinstance(state.notifier, LoggingNudgeNotifier)
    for name in ("identity_client", "job_client", "candidate_client", "email_engine"):
        assert getattr(state, name) is not None
    assert state.sweep_service is not None and state.work_handler is not None


def test_selectors_choose_the_implementations(configure: pytest.MonkeyPatch) -> None:
    configure.setenv("NOTIFIER", "email")
    configure.setenv("SWEEP_TRIGGER", "disabled")
    get_settings.cache_clear()
    app = create_app()
    assert isinstance(app.state.notifier, EmailNudgeNotifier)
    assert isinstance(app.state.sweep_trigger, DisabledSweepTrigger)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("SWEEP_TRIGGER", "cron"),
        ("QUEUE_KIND", "sqs"),
        ("NOTIFIER", "sms"),
        ("STALE_AFTER_DAYS", "14"),
        ("NUDGE_EMAIL_AFTER_DAYS", "0"),
        ("EMAIL_SENDER", "ses"),
        ("APP_ENV", "prod"),
    ],
)
def test_bad_configuration_refuses_to_start(
    configure: pytest.MonkeyPatch, key: str, value: str
) -> None:
    configure.setenv(key, value)
    get_settings.cache_clear()
    with pytest.raises(Exception) as exc_info:
        create_app()
    if key != "EMAIL_SENDER":
        assert isinstance(exc_info.value, ApplicationServiceConfigError)


async def test_health_live_works_with_no_peer_running(configure: pytest.MonkeyPatch) -> None:
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/health/live")
    assert response.status_code == 200
    assert response.json()["status"] == "alive"


class _FakeSweep:
    def __init__(self) -> None:
        self.runs = 0

    async def run_once(self) -> SweepResult:
        self.runs += 1
        return SweepResult()


class _FakeHandler:
    def __init__(self) -> None:
        self.items: list[WorkItem] = []

    async def handle(self, item: WorkItem) -> None:
        self.items.append(item)


async def test_lifespan_starts_and_stops_the_queue_and_the_trigger(
    configure: pytest.MonkeyPatch,
) -> None:
    app = create_app()
    sweep, handler, trigger = _FakeSweep(), _FakeHandler(), ManualSweepTrigger()
    app.state.sweep_service = sweep
    app.state.work_handler = handler
    app.state.sweep_trigger = trigger
    queue: LocalQueue = app.state.queue
    item = WorkItem(WorkKind.PLACEMENT, uuid.uuid4())

    async with app.router.lifespan_context(app):
        # The trigger runs the sweep; the queue delivers to the handler.
        await trigger.tick()
        assert sweep.runs == 1
        await queue.enqueue(item)
        await queue.join()
        assert handler.items == [item]

    with pytest.raises(RuntimeError):
        await trigger.tick()  # stopped
    await queue.enqueue(item)
    assert handler.items == [item]  # the consumer is gone


async def test_the_enqueue_used_by_requests_is_the_queues(configure: pytest.MonkeyPatch) -> None:
    from starlette.requests import Request

    from app.api.deps import get_enqueue

    app = create_app()
    request = Request({"type": "http", "app": app})
    assert get_enqueue(request) == app.state.queue.enqueue
