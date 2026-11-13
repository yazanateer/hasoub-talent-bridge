"""AI-usable notes for matching (contract C2), over HTTP or none.

``NotesRead`` is the only notes type in ai-matching-service and it is produced
only here, so a note that did not come through this contract cannot be passed to
scoring, search or a model input (Requirement 6.1, 6.6). The contract is
candidate-file-and-admin-notes' AI_Notes_Contract: it reads only the AI-usable
note table, and has no parameter to request anything else. A human-only note has
no path into this service.

Contract consumed (``http``), with the ``X-Internal-Credential`` header:

- ``GET /internal/candidates/{record_id}/ai-notes`` answers ``200 {record_id,
  notes: [{note_id, body, created_at, updated_at}]}``; an erased or unknown
  record answers an empty list.

The fingerprint is computed here, not by the owner: sha256 over the sorted
``(note_id, updated_at)`` pairs, ``"none"`` for no notes. It changes exactly when
a note is added, removed or edited, which marks dependent results stale (6.4).
"""

import hashlib
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

import httpx
from pydantic import BaseModel, ValidationError

from app.clients.candidate import CandidateServiceUnavailableError
from app.core.config import NOTES_SOURCE_KINDS, Settings

logger = logging.getLogger(__name__)

# Fixed error messages: httpx errors embed the request URL, an internal address.
_FAILED = "candidate-service request failed"
_BAD_STATUS = "candidate-service returned an unexpected status"
_BAD_BODY = "candidate-service returned an invalid body"
_CREDENTIAL_REJECTED = "candidate-service rejected the AI notes credential"

NO_NOTES_FINGERPRINT = "none"


@dataclass(frozen=True)
class AiUsableNote:
    note_id: str
    text: str
    updated_at: datetime


@dataclass(frozen=True)
class NotesRead:
    """A candidate's AI-usable notes and their fingerprint; nothing else exists."""

    record_id: str
    notes: tuple[AiUsableNote, ...] = ()
    fingerprint: str = NO_NOTES_FINGERPRINT


class _NoteWire(BaseModel):
    note_id: str
    body: str
    updated_at: datetime


class _NotesWire(BaseModel):
    record_id: str
    notes: list[_NoteWire]


def notes_fingerprint(notes: Sequence[AiUsableNote]) -> str:
    """sha256 over the sorted ``(note_id, updated_at)`` pairs; ``"none"`` when empty."""
    if not notes:
        return NO_NOTES_FINGERPRINT
    pairs = sorted((note.note_id, note.updated_at.astimezone(UTC).isoformat()) for note in notes)
    digest = hashlib.sha256()
    for note_id, updated_at in pairs:
        digest.update(f"{note_id}|{updated_at}\n".encode())
    return digest.hexdigest()


class NotesClient(Protocol):
    async def ai_usable_notes(self, record_id: str) -> NotesRead: ...


class NoNotesClient:
    """``NOTES_SOURCE_KIND=none``: no call is made and every candidate has no notes."""

    async def ai_usable_notes(self, record_id: str) -> NotesRead:
        return NotesRead(record_id=record_id)


class HttpNotesClient:
    def __init__(
        self,
        *,
        base_url: str,
        timeout_seconds: float,
        credential: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=base_url,
            timeout=timeout_seconds,
            transport=transport,
            headers={"X-Internal-Credential": credential},
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def ai_usable_notes(self, record_id: str) -> NotesRead:
        try:
            response = await self._http.get(f"/internal/candidates/{record_id}/ai-notes")
        except httpx.HTTPError as exc:
            raise CandidateServiceUnavailableError(_FAILED) from exc
        if response.status_code in (httpx.codes.UNAUTHORIZED, httpx.codes.FORBIDDEN):
            # Not a user error: the two services disagree on INTERNAL_AI_NOTES_TOKEN.
            logger.error("candidate-service rejected the AI notes credential; check configuration")
            raise CandidateServiceUnavailableError(_CREDENTIAL_REJECTED)
        if response.status_code != httpx.codes.OK:
            raise CandidateServiceUnavailableError(_BAD_STATUS)
        try:
            wire = _NotesWire.model_validate_json(response.content)
        except ValidationError as exc:
            raise CandidateServiceUnavailableError(_BAD_BODY) from exc
        if wire.record_id != record_id:
            raise CandidateServiceUnavailableError(_BAD_BODY)
        notes = tuple(
            AiUsableNote(note_id=note.note_id, text=note.body, updated_at=note.updated_at)
            for note in wire.notes
        )
        return NotesRead(record_id=record_id, notes=notes, fingerprint=notes_fingerprint(notes))


def build_notes_client(settings: Settings) -> NotesClient:
    """Notes source selected by NOTES_SOURCE_KIND; an unknown kind fails startup (8.6)."""
    if settings.notes_source_kind == "none":
        return NoNotesClient()
    if settings.notes_source_kind == "http":
        if not settings.internal_ai_notes_token:
            raise ValueError("NOTES_SOURCE_KIND 'http' requires INTERNAL_AI_NOTES_TOKEN")
        return HttpNotesClient(
            base_url=settings.candidate_service_base_url,
            timeout_seconds=settings.candidate_client_timeout_seconds,
            credential=settings.internal_ai_notes_token,
        )
    names = ", ".join(repr(kind) for kind in NOTES_SOURCE_KINDS)
    raise ValueError(
        f"Unknown NOTES_SOURCE_KIND {settings.notes_source_kind!r}; supported: {names}"
    )
