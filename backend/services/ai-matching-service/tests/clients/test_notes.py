"""Notes sources: the HTTP client against spec 6's AI_Notes_Contract, and none."""

import dataclasses
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest

from app.clients import notes as notes_module
from app.clients.candidate import CandidateServiceUnavailableError
from app.clients.notes import (
    NO_NOTES_FINGERPRINT,
    AiUsableNote,
    HttpNotesClient,
    NoNotesClient,
    NotesRead,
    build_notes_client,
    notes_fingerprint,
)
from app.core.config import Settings

BASE = "http://candidate.internal:8002"
CREDENTIAL = "shared-notes-token"
RECORD_ID = "00000000-0000-0000-0000-000000000007"
NOW = datetime(2026, 11, 9, 12, 0, tzinfo=UTC)


def _settings(**overrides: Any) -> Settings:
    return Settings(database_url="postgresql+asyncpg://unused/x", **overrides)


def _http(handler: object) -> HttpNotesClient:
    return HttpNotesClient(
        base_url=BASE,
        timeout_seconds=1,
        credential=CREDENTIAL,
        transport=httpx.MockTransport(handler),  # type: ignore[arg-type]
    )


def _wire(*notes: dict[str, Any], record_id: str = RECORD_ID) -> dict[str, Any]:
    return {"record_id": record_id, "notes": list(notes)}


def _note(note_id: str, body: str, updated_at: str = "2026-11-09T12:00:00Z") -> dict[str, Any]:
    return {
        "note_id": note_id,
        "body": body,
        "created_at": "2026-11-08T09:00:00Z",
        "updated_at": updated_at,
    }


# --- http ------------------------------------------------------------------------


async def test_http_reads_the_ai_notes_contract_with_its_credential() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=_wire(_note("n1", "Strong in Go."), _note("n2", "Calm.")))

    read = await _http(handle).ai_usable_notes(RECORD_ID)

    [request] = seen
    assert request.method == "GET"
    assert request.url.path == f"/internal/candidates/{RECORD_ID}/ai-notes"
    assert request.headers["X-Internal-Credential"] == CREDENTIAL
    assert "X-Internal-Key" not in request.headers
    assert not request.url.params  # no tier or any other selector exists (6.1)
    assert read.record_id == RECORD_ID
    assert [(n.note_id, n.text) for n in read.notes] == [("n1", "Strong in Go."), ("n2", "Calm.")]
    assert read.fingerprint == notes_fingerprint(read.notes) != NO_NOTES_FINGERPRINT


async def test_http_empty_list_has_the_none_fingerprint() -> None:
    client = _http(lambda _: httpx.Response(200, json=_wire()))

    read = await client.ai_usable_notes(RECORD_ID)

    assert read == NotesRead(record_id=RECORD_ID, notes=(), fingerprint="none")


async def test_http_answer_for_another_record_is_refused() -> None:
    client = _http(lambda _: httpx.Response(200, json=_wire(record_id="someone-else")))

    with pytest.raises(CandidateServiceUnavailableError):
        await client.ai_usable_notes(RECORD_ID)


def _timeout(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("timed out", request=request)


def _refused(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("refused", request=request)


@pytest.mark.parametrize(
    "handler",
    [
        _timeout,
        _refused,
        lambda _: httpx.Response(500),
        lambda _: httpx.Response(401),
        lambda _: httpx.Response(403),
        lambda _: httpx.Response(404),
        lambda _: httpx.Response(200, text="not json"),
        lambda _: httpx.Response(200, json={"record_id": RECORD_ID, "notes": [{"note_id": "n"}]}),
    ],
)
async def test_http_faults_raise_unavailable_without_leaking_address_or_credential(
    handler: object,
) -> None:
    with pytest.raises(CandidateServiceUnavailableError) as exc_info:
        await _http(handler).ai_usable_notes(RECORD_ID)

    message = str(exc_info.value)
    assert "candidate.internal" not in message and "http" not in message
    assert CREDENTIAL not in message


# --- none ------------------------------------------------------------------------


async def test_no_notes_client_returns_empty_with_the_none_fingerprint() -> None:
    read = await NoNotesClient().ai_usable_notes(RECORD_ID)

    assert read == NotesRead(record_id=RECORD_ID)
    assert read.notes == () and read.fingerprint == NO_NOTES_FINGERPRINT == "none"


# --- fingerprint -----------------------------------------------------------------


def test_fingerprint_is_order_independent_and_tracks_changes_not_text() -> None:
    a = AiUsableNote(note_id="n1", text="a", updated_at=NOW)
    b = AiUsableNote(note_id="n2", text="b", updated_at=NOW + timedelta(minutes=1))
    edited = dataclasses.replace(a, text="a (edited)", updated_at=NOW + timedelta(seconds=1))
    same_stamp = dataclasses.replace(a, text="different text, same stamp")

    assert notes_fingerprint([]) == "none"
    assert notes_fingerprint([a, b]) == notes_fingerprint([b, a])
    assert len(notes_fingerprint([a, b])) == 64
    assert notes_fingerprint([a]) != notes_fingerprint([edited])  # an edit
    assert notes_fingerprint([a]) != notes_fingerprint([a, b])  # an addition
    assert notes_fingerprint([a]) == notes_fingerprint([same_stamp])


def test_fingerprint_is_timezone_independent() -> None:
    utc = AiUsableNote(note_id="n1", text="a", updated_at=NOW)
    local = dataclasses.replace(utc, updated_at=NOW.astimezone())

    assert notes_fingerprint([utc]) == notes_fingerprint([local])


# --- the only notes type ---------------------------------------------------------


def test_notes_read_is_immutable_and_has_no_tier_or_author() -> None:
    fields = {field.name for field in dataclasses.fields(NotesRead)}
    note_fields = {field.name for field in dataclasses.fields(AiUsableNote)}

    assert fields == {"record_id", "notes", "fingerprint"}
    assert note_fields == {"note_id", "text", "updated_at"}
    with pytest.raises(dataclasses.FrozenInstanceError):
        NotesRead(record_id=RECORD_ID).fingerprint = "x"  # type: ignore[misc]


def test_notes_module_has_no_route_to_another_tier() -> None:
    """6.1: the client can only name the AI_Notes_Contract; nothing selects a tier."""
    source = notes_module.__file__
    assert source is not None
    with open(source, encoding="utf-8") as handle:
        code = handle.read()

    assert code.count("/internal/candidates/") == 2  # the docstring and the one call
    assert "admin_note" not in code and "params=" not in code
    assert "human_only" not in code.replace("human-only", "")


# --- factory ---------------------------------------------------------------------


def test_factory_selects_the_source_by_kind() -> None:
    assert isinstance(build_notes_client(_settings()), NoNotesClient)
    http = build_notes_client(
        _settings(notes_source_kind="http", internal_ai_notes_token=CREDENTIAL)
    )
    assert isinstance(http, HttpNotesClient)


def test_factory_refuses_http_without_a_credential() -> None:
    settings = _settings()
    object.__setattr__(settings, "notes_source_kind", "http")  # bypass Settings validation

    with pytest.raises(ValueError, match="requires INTERNAL_AI_NOTES_TOKEN"):
        build_notes_client(settings)


def test_factory_rejects_an_unknown_kind_naming_the_supported_ones() -> None:
    settings = _settings()
    object.__setattr__(settings, "notes_source_kind", "kafka")

    with pytest.raises(
        ValueError, match=r"Unknown NOTES_SOURCE_KIND 'kafka'; supported: 'none', 'http'"
    ):
        build_notes_client(settings)
