"""Typed client for candidate-service's internal parse contract.

The only place candidate-service's address is known. Used by the parse worker to
fetch the Original_File through the time-limited presigned-style URL carried on
the parse request, and to report the terminal Parse_Status to the status-callback
URL carried on the same request (cv-upload-and-parsing 5.5).

Callbacks always go to the configured candidate-service base: only the path and
query of ``callback_url`` are used, so a parse request can never direct this
service to post elsewhere. ``file_url`` may be absolute (a cloud object-store
presigned URL) or relative to the candidate-service base (local object store).

Contract consumed: ``POST {callback path}?token=...`` with ``{attempt,
parse_status}``, where ``parse_status`` is ``Parsed`` or ``Failed``; ``204`` on
success, including for a repeated report (idempotent).

matching-and-scoring adds the override timeline event (contract C6), with the
shared ``X-Internal-Key`` header: ``POST /internal/matching/timeline-events`` with
``{record_id, event_type, actor_id, detail, idempotency_key}``; ``204`` on
success and for a repeated ``idempotency_key``, ``404`` for an unknown or erased
record.
"""

import asyncio
import logging
from typing import Any, Literal, Protocol
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel

logger = logging.getLogger(__name__)

# Fixed error messages: httpx errors embed the request URL, an internal address.
_FAILED = "candidate-service request failed"
_BAD_STATUS = "candidate-service returned an unexpected status"
_FILE_FAILED = "the CV file could not be fetched"
_KEY_REJECTED = "candidate-service rejected the internal service key"
_KEY_MISSING = "no internal service key is configured for candidate-service"
_EVENT_REJECTED = "candidate-service refused the timeline event"


class CandidateServiceUnavailableError(Exception):
    """candidate-service timed out, was unreachable or answered 5xx after retries."""


class CallbackRejectedError(Exception):
    """candidate-service refused the report (4xx); retrying cannot help."""


class FileFetchError(Exception):
    """The Original_File URL could not be read (expired, missing or unreachable)."""


class TimelineEventRejectedError(Exception):
    """candidate-service refused the timeline event (4xx); retrying cannot help."""


class TimelineEventOut(BaseModel):
    """C6 body: the override event for one candidate's timeline.

    ``idempotency_key`` is the Override_Log id, so a re-delivery never writes a
    second entry. ``detail`` carries the job id and title, the score and the band.
    """

    record_id: str
    event_type: Literal["match_override_recommended"] = "match_override_recommended"
    actor_id: str
    detail: dict[str, Any]
    idempotency_key: str


class StatusCallbackClient(Protocol):
    async def fetch_original_file(self, file_url: str) -> bytes: ...

    async def report_status(
        self, *, callback_url: str, cv_version_id: str, attempt: int, parse_status: str
    ) -> None: ...

    async def post_timeline_event(self, event: TimelineEventOut) -> None: ...


def _path_and_query(url: str) -> str:
    parts = urlsplit(url)
    return parts.path + (f"?{parts.query}" if parts.query else "")


class HttpStatusCallbackClient:
    def __init__(
        self,
        *,
        base_url: str,
        timeout_seconds: float,
        retries: int = 3,
        backoff_seconds: float = 0.5,
        internal_key: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=base_url, timeout=timeout_seconds, transport=transport
        )
        self._retries = retries
        self._backoff = backoff_seconds
        # Presented only on /internal/matching/*, never on the parse callbacks.
        self._internal_key = internal_key

    async def aclose(self) -> None:
        await self._http.aclose()

    async def fetch_original_file(self, file_url: str) -> bytes:
        try:
            response = await self._http.get(file_url)
        except httpx.HTTPError as exc:
            raise FileFetchError(_FILE_FAILED) from exc
        if response.status_code != httpx.codes.OK:
            raise FileFetchError(_FILE_FAILED)
        return response.content

    async def report_status(
        self, *, callback_url: str, cv_version_id: str, attempt: int, parse_status: str
    ) -> None:
        """Report the outcome, retrying transient failures (transport errors, 5xx)."""
        path = _path_and_query(callback_url)
        if f"/cv-versions/{cv_version_id}/" not in path:
            raise CallbackRejectedError("callback URL does not match the CV version")
        body = {"attempt": attempt, "parse_status": parse_status}
        for remaining in range(self._retries - 1, -1, -1):
            try:
                response = await self._http.post(path, json=body)
            except httpx.HTTPError as exc:
                if not remaining:
                    raise CandidateServiceUnavailableError(_FAILED) from exc
            else:
                if response.is_success:
                    return
                if response.is_client_error:
                    raise CallbackRejectedError(_BAD_STATUS)
                if not remaining:
                    raise CandidateServiceUnavailableError(_BAD_STATUS)
            await asyncio.sleep(self._backoff * (self._retries - remaining))

    async def post_timeline_event(self, event: TimelineEventOut) -> None:
        """Deliver the override event, retrying transient failures like ``report_status``.

        Transport errors and 5xx are retried; a rejected key is a configuration
        fault and is reported as unavailable; any other 4xx (an unknown or erased
        record, an invalid body) cannot succeed on retry.
        """
        if not self._internal_key:
            raise CandidateServiceUnavailableError(_KEY_MISSING)
        headers = {"X-Internal-Key": self._internal_key}
        body = event.model_dump(mode="json")
        for remaining in range(self._retries - 1, -1, -1):
            try:
                response = await self._http.post(
                    "/internal/matching/timeline-events", json=body, headers=headers
                )
            except httpx.HTTPError as exc:
                if not remaining:
                    raise CandidateServiceUnavailableError(_FAILED) from exc
            else:
                if response.is_success:
                    return
                if response.status_code == httpx.codes.UNAUTHORIZED:
                    logger.error(
                        "candidate-service rejected the internal service key; check configuration"
                    )
                    raise CandidateServiceUnavailableError(_KEY_REJECTED)
                if response.is_client_error:
                    raise TimelineEventRejectedError(_EVENT_REJECTED)
                if not remaining:
                    raise CandidateServiceUnavailableError(_BAD_STATUS)
            await asyncio.sleep(self._backoff * (self._retries - remaining))
