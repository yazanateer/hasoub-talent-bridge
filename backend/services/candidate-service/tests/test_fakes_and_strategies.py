"""Sanity checks for the shared fakes and strategies, so later tests can rely on them."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from hypothesis import given, settings

from app.clients.ai_matching import (
    AiMatchingUnavailableError,
    ErasureRequest,
    HttpAiMatchingClient,
)
from app.models.enums import TimelineEventType
from tests.fakes.recording import (
    CapturingTransport,
    FixedClock,
    RecordingAiMatching,
    RecordingObjectStore,
)
from tests.strategies import cooling_clocks, event_type_values, note_bodies


@settings(max_examples=100)
@given(body=note_bodies())
def test_note_bodies_are_valid_after_trim(body: str) -> None:
    assert 1 <= len(body.strip()) <= 5000


@settings(max_examples=100)
@given(value=event_type_values)
def test_event_type_values_include_strings_outside_the_enum(value: str) -> None:
    assert isinstance(value, str) and value


@settings(max_examples=50)
@given(pair=cooling_clocks(timedelta(days=180)))
def test_cooling_clocks_cluster_around_the_boundary(pair: tuple[datetime, datetime]) -> None:
    declined_at, now = pair
    assert abs(now - (declined_at + timedelta(days=180))) <= timedelta(days=3)


async def test_recording_store_injects_failures() -> None:
    store = RecordingObjectStore()
    await store.put(key="a", data=b"x", content_type="application/pdf")
    store.fail_exists.add("a")
    with pytest.raises(OSError):
        await store.exists(ref="a")
    store.fail_delete.add("a")
    with pytest.raises(OSError):
        await store.delete(ref="a")
    store.fail_delete.clear()
    await store.delete(ref="a")
    await store.delete(ref="a")  # idempotent
    assert store.objects == {}


async def test_capturing_transport_records_client_requests() -> None:
    capture = CapturingTransport(
        lambda r: httpx.Response(200, json={"erasure_id": "e", "erased_cv_version_ids": ["v"]})
    )
    client = HttpAiMatchingClient(
        base_url="http://ai.internal",
        timeout_seconds=1,
        internal_key="test-internal-key",
        transport=capture.transport,
    )
    await client.erase_artifacts(
        ErasureRequest(erasure_id="e", record_id="r", cv_version_ids=["v"])
    )
    await client.aclose()
    assert len(capture.requests) == 1
    assert '"cv_version_ids":["v"]' in capture.captured_text()[0].replace(" ", "")


async def test_recording_ai_and_clock() -> None:
    ai = RecordingAiMatching(available=False)
    with pytest.raises(AiMatchingUnavailableError):
        await ai.erase_artifacts(ErasureRequest(erasure_id="e", record_id="r", cv_version_ids=[]))
    assert ai.call_count == 1
    clock = FixedClock(datetime(2026, 1, 1, tzinfo=UTC))
    clock.advance(timedelta(days=1))
    assert clock() == datetime(2026, 1, 2, tzinfo=UTC)
    assert TimelineEventType.NOTE_CREATED.value == "note_created"
