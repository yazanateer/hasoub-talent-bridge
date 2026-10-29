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
"""

import asyncio
from typing import Protocol
from urllib.parse import urlsplit

import httpx

# Fixed error messages: httpx errors embed the request URL, an internal address.
_FAILED = "candidate-service request failed"
_BAD_STATUS = "candidate-service returned an unexpected status"
_FILE_FAILED = "the CV file could not be fetched"


class CandidateServiceUnavailableError(Exception):
    """candidate-service timed out, was unreachable or answered 5xx after retries."""


class CallbackRejectedError(Exception):
    """candidate-service refused the report (4xx); retrying cannot help."""


class FileFetchError(Exception):
    """The Original_File URL could not be read (expired, missing or unreachable)."""


class StatusCallbackClient(Protocol):
    async def fetch_original_file(self, file_url: str) -> bytes: ...

    async def report_status(
        self, *, callback_url: str, cv_version_id: str, attempt: int, parse_status: str
    ) -> None: ...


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
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=base_url, timeout=timeout_seconds, transport=transport
        )
        self._retries = retries
        self._backoff = backoff_seconds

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
