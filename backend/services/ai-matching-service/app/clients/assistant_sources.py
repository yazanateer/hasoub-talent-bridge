"""The Assistant's sources: other services' public endpoints, called as the Asker.

Every call carries the Asker's own bearer token, so the target service applies its
existing role check and row-level rule: the Assistant can read exactly what the
Asker could open in a browser tab, and nothing more (ai-help-assistant 2.1, 2.2).
Every response is read into a projection from ``app.schemas.assistant_context``,
which keeps only allowlisted fields (2.4, 2.7). Only GET is ever sent (4.1).

The token is used for one request and never stored or logged. Error messages are
fixed strings: httpx errors embed request URLs, which are internal addresses.

This module holds the candidate-service part (task 2.2); job-service,
application-service and identity-service follow in task 2.3.
"""

import uuid
from datetime import date
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.schemas.assistant_context import (
    CandidateFileForAssistant,
    CandidateListItem,
    CandidatePage,
    CandidateSelf,
    CvSelf,
    MeetingAdmin,
    SchedulingSelf,
    ThreadPage,
    ThreadSummary,
)

_P = TypeVar("_P", bound=BaseModel)

_UNAVAILABLE = "the source could not be read"
_REFUSED = "the source refused the request"
_BAD_BODY = "the source returned an unexpected body"


class SourceUnavailable(Exception):
    """Timed out, unreachable, 5xx, or an unreadable body: this Topic adds no Facts."""


class SourceRefused(Exception):
    """401 or 403: the Asker may not read this. Treated like no data, never retried."""


class _Source:
    def __init__(
        self,
        *,
        base_url: str,
        timeout_seconds: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=base_url, timeout=timeout_seconds, transport=transport
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _get(
        self,
        path: str,
        token: str,
        model: type[_P],
        *,
        params: dict[str, str | int] | None = None,
        missing_is_none: bool = False,
    ) -> _P | None:
        try:
            response = await self._http.get(
                path, params=params, headers={"Authorization": f"Bearer {token}"}
            )
        except httpx.HTTPError as exc:
            raise SourceUnavailable(_UNAVAILABLE) from exc
        status = response.status_code
        if status in (httpx.codes.UNAUTHORIZED, httpx.codes.FORBIDDEN):
            raise SourceRefused(_REFUSED)
        if status == httpx.codes.NOT_FOUND and missing_is_none:
            return None
        if status != httpx.codes.OK:
            raise SourceUnavailable(_UNAVAILABLE)
        try:
            return model.model_validate_json(response.content)
        except ValidationError as exc:
            raise SourceUnavailable(_BAD_BODY) from exc

    async def _get_list(
        self,
        path: str,
        token: str,
        model: type[_P],
        *,
        params: dict[str, str | int] | None = None,
    ) -> list[_P]:
        try:
            response = await self._http.get(
                path, params=params, headers={"Authorization": f"Bearer {token}"}
            )
        except httpx.HTTPError as exc:
            raise SourceUnavailable(_UNAVAILABLE) from exc
        if response.status_code in (httpx.codes.UNAUTHORIZED, httpx.codes.FORBIDDEN):
            raise SourceRefused(_REFUSED)
        if response.status_code != httpx.codes.OK:
            raise SourceUnavailable(_UNAVAILABLE)
        try:
            raw = response.json()
            if not isinstance(raw, list):
                raise SourceUnavailable(_BAD_BODY)
            return [model.model_validate(item) for item in raw]
        except (ValueError, ValidationError) as exc:
            raise SourceUnavailable(_BAD_BODY) from exc


class CandidateSources(_Source):
    """candidate-service, Candidate and HL_Admin endpoints (design, "Sources")."""

    # --- the Candidate's own data --------------------------------------------------

    async def me(self, token: str) -> CandidateSelf | None:
        """``None`` when the Candidate has not registered a record yet."""
        return await self._get("/candidates/me", token, CandidateSelf, missing_is_none=True)

    async def my_cv(self, token: str) -> CvSelf | None:
        return await self._get("/candidates/me/cv", token, CvSelf, missing_is_none=True)

    async def my_scheduling(self, token: str) -> SchedulingSelf | None:
        return await self._get(
            "/candidates/me/scheduling-request", token, SchedulingSelf, missing_is_none=True
        )

    async def my_threads(self, token: str) -> list[ThreadSummary]:
        page = await self._get("/candidates/me/threads", token, ThreadPage)
        return list(page.items) if page is not None else []

    # --- HL_Admin ------------------------------------------------------------------

    async def admin_candidates(
        self,
        token: str,
        *,
        state: str | None = None,
        name_contains: str | None = None,
        limit: int = 25,
    ) -> CandidatePage:
        params: dict[str, str | int] = {"limit": limit}
        if state is not None:
            params["state"] = state
        if name_contains:
            params["q"] = name_contains
        page = await self._get("/admin/candidates", token, CandidatePage, params=params)
        if page is None:
            raise SourceUnavailable(_UNAVAILABLE)
        return page

    async def admin_review_queue(self, token: str) -> list[CandidateListItem]:
        return await self._get_list("/admin/review-queue", token, CandidateListItem)

    async def admin_meetings_on(
        self, token: str, *, day: date, utc_offset_minutes: int
    ) -> list[MeetingAdmin]:
        return await self._get_list(
            "/admin/meetings",
            token,
            MeetingAdmin,
            params={"day": day.isoformat(), "utc_offset_minutes": utc_offset_minutes},
        )

    async def admin_pending_outcomes(self, token: str) -> list[MeetingAdmin]:
        return await self._get_list("/admin/meetings/pending-outcome", token, MeetingAdmin)

    async def admin_file(
        self, token: str, record_id: uuid.UUID
    ) -> CandidateFileForAssistant | None:
        """Reads the file through the endpoint that records the admin's file view (2.9)."""
        return await self._get(
            f"/admin/candidates/{record_id}/file",
            token,
            CandidateFileForAssistant,
            missing_is_none=True,
        )
