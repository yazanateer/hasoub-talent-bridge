"""Typed client for ai-matching-service's published parse contract.

The only place ai-matching-service's address is known. candidate-service never
reads ai-matching-service's database; parsing artifacts are fetched per request
and never stored here as canonical data (cv-upload-and-parsing 3.3, 3.5).

Contract consumed:

- ``POST /parse-jobs`` with ``{cv_version_id, attempt, file_url, file_type,
  callback_url}`` answers ``202 {cv_version_id, parse_status}``. ``file_url`` is a
  time-limited presigned-style URL; ``callback_url`` is this service's internal
  status-callback path. Either may be relative, in which case ai-matching-service
  resolves it against its configured candidate-service base URL.
- ``GET /cv-versions/{cv_version_id}/extraction`` answers ``200 {cv_version_id,
  fields: [{name, value, confidence, provenance: {start, end, text}}]}``.
- ``POST /internal/profile-events`` with ``{record_id, facts_version_id,
  occurred_at}`` and the shared ``X-Internal-Key`` header answers ``202
  {accepted: true}`` (matching-and-scoring C3). Idempotent on the matching side;
  the caller logs a failure and never raises it to the Candidate, since the
  matching reconcile heals a missed event.
- ``POST /erasure-requests`` with ``{erasure_id, record_id, cv_version_ids}``
  answers ``200 {erasure_id, erased_cv_version_ids}``; idempotent, so a repeat
  returns the same body (candidate-file-and-admin-notes 13.5, design D1).

This module carries only opaque identifiers and CV parse inputs. It must never
import the human-only note model or the admin notes service (Requirement 6.1).
"""

import uuid
from datetime import datetime
from typing import Protocol

import httpx
from pydantic import BaseModel, ValidationError

# Fixed error messages: httpx errors embed the request URL, which is an internal
# address that must never reach the frontend (5.8).
_FAILED = "ai-matching-service request failed"
_BAD_STATUS = "ai-matching-service returned an unexpected status"
_BAD_BODY = "ai-matching-service returned an invalid body"


class AiMatchingUnavailableError(Exception):
    """ai-matching-service timed out, was unreachable or returned an unexpected response."""


class ParseRequest(BaseModel):
    cv_version_id: str
    attempt: int
    file_url: str
    file_type: str
    callback_url: str


class ParseAccepted(BaseModel):
    cv_version_id: str
    parse_status: str


class FieldProvenance(BaseModel):
    """Span ``[start, end)`` of the Raw_Extraction the value was derived from."""

    start: int
    end: int
    text: str


class ExtractedField(BaseModel):
    name: str
    value: str
    confidence: float
    provenance: FieldProvenance


class StructuredExtraction(BaseModel):
    cv_version_id: str
    fields: list[ExtractedField]


class ProfileConfirmedEvent(BaseModel):
    """C3 body: identifiers only, as opaque strings on the wire."""

    record_id: str
    facts_version_id: str
    occurred_at: datetime


class ErasureRequest(BaseModel):
    erasure_id: str
    record_id: str
    cv_version_ids: list[str]
    # job-alerts 1.2: lets ai-matching-service erase what it keys by account.
    # Left out of the body when unknown (requests fulfilled before it existed).
    account_identifier: str | None = None


class ErasureAck(BaseModel):
    erasure_id: str
    erased_cv_version_ids: list[str]


class AiMatchingClient(Protocol):
    async def request_parse(self, req: ParseRequest) -> ParseAccepted: ...

    async def get_structured_extraction(self, cv_version_id: str) -> StructuredExtraction: ...

    async def notify_profile_confirmed(
        self, *, record_id: uuid.UUID, facts_version_id: uuid.UUID, occurred_at: datetime
    ) -> None: ...

    async def erase_artifacts(self, req: ErasureRequest) -> ErasureAck: ...


class HttpAiMatchingClient:
    def __init__(
        self,
        *,
        base_url: str,
        timeout_seconds: float,
        internal_key: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=base_url, timeout=timeout_seconds, transport=transport
        )
        # Presented only on the /internal/* contract, never on the parse routes.
        self._internal_headers = {"X-Internal-Key": internal_key}

    async def aclose(self) -> None:
        await self._http.aclose()

    async def request_parse(self, req: ParseRequest) -> ParseAccepted:
        try:
            response = await self._http.post("/parse-jobs", json=req.model_dump())
        except httpx.HTTPError as exc:
            raise AiMatchingUnavailableError(_FAILED) from exc
        if response.status_code not in (httpx.codes.OK, httpx.codes.ACCEPTED):
            raise AiMatchingUnavailableError(_BAD_STATUS)
        try:
            return ParseAccepted.model_validate_json(response.content)
        except ValidationError as exc:
            raise AiMatchingUnavailableError(_BAD_BODY) from exc

    async def get_structured_extraction(self, cv_version_id: str) -> StructuredExtraction:
        try:
            response = await self._http.get(f"/cv-versions/{cv_version_id}/extraction")
        except httpx.HTTPError as exc:
            raise AiMatchingUnavailableError(_FAILED) from exc
        if response.status_code != httpx.codes.OK:
            raise AiMatchingUnavailableError(_BAD_STATUS)
        try:
            return StructuredExtraction.model_validate_json(response.content)
        except ValidationError as exc:
            raise AiMatchingUnavailableError(_BAD_BODY) from exc

    async def notify_profile_confirmed(
        self, *, record_id: uuid.UUID, facts_version_id: uuid.UUID, occurred_at: datetime
    ) -> None:
        event = ProfileConfirmedEvent(
            record_id=str(record_id),
            facts_version_id=str(facts_version_id),
            occurred_at=occurred_at,
        )
        try:
            response = await self._http.post(
                "/internal/profile-events",
                json=event.model_dump(mode="json"),
                headers=self._internal_headers,
            )
        except httpx.HTTPError as exc:
            raise AiMatchingUnavailableError(_FAILED) from exc
        if response.status_code not in (httpx.codes.OK, httpx.codes.ACCEPTED):
            raise AiMatchingUnavailableError(_BAD_STATUS)

    async def erase_artifacts(self, req: ErasureRequest) -> ErasureAck:
        try:
            response = await self._http.post(
                "/erasure-requests", json=req.model_dump(exclude_none=True)
            )
        except httpx.HTTPError as exc:
            raise AiMatchingUnavailableError(_FAILED) from exc
        if response.status_code != httpx.codes.OK:
            raise AiMatchingUnavailableError(_BAD_STATUS)
        try:
            ack = ErasureAck.model_validate_json(response.content)
        except ValidationError as exc:
            raise AiMatchingUnavailableError(_BAD_BODY) from exc
        if ack.erasure_id != req.erasure_id:
            raise AiMatchingUnavailableError(_BAD_BODY)
        return ack
