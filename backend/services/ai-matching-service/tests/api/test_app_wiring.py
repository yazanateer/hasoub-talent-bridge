"""The application's wiring: peers, both queues and the workers' start and stop."""

from collections.abc import Iterator

import pytest

from app.core.config import get_settings
from app.main import create_app
from app.services.invocations import LoggedEmbeddingClient, LoggedModelClient
from app.services.queue import LocalQueue
from app.wiring import MatchingPeers


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy")
    # No periodic pass: nothing here may reach for a database or a peer.
    monkeypatch.setenv("MATCH_RECONCILE_INTERVAL_SECONDS", "0")
    get_settings.cache_clear()
    # The Settings built by create_app stay cached afterwards, as after the import in
    # conftest; clearing the cache here would leave later tests without a DATABASE_URL.
    yield


def test_the_app_holds_the_guarded_peers_and_its_own_match_queue() -> None:
    app = create_app()

    peers = app.state.matching
    assert isinstance(peers, MatchingPeers)
    assert isinstance(peers.model, LoggedModelClient)
    assert isinstance(peers.embeddings, LoggedEmbeddingClient)
    assert isinstance(peers.queue, LocalQueue) and peers.queue is not app.state.queue
    assert peers.settings.match_reconcile_interval_seconds == 0


async def test_the_lifespan_starts_and_stops_both_queues() -> None:
    app = create_app()
    parse_queue, match_queue = app.state.queue, app.state.matching.queue

    async with app.router.lifespan_context(app):
        # LocalQueue keeps its consumer task here; a stopped queue has none.
        assert parse_queue._consumer is not None
        assert match_queue._consumer is not None
    assert parse_queue._consumer is None and match_queue._consumer is None
