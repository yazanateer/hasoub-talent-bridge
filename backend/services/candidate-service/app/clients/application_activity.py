"""Candidate_Activity_Source: the only way candidate-service learns about
application activity (admin-dashboard-and-analytics 2.2, 7.5, 7.6).

The newest application status change each Candidate made is computed by
application-service, never here. Two kinds, selected by
CANDIDATE_ACTIVITY_SOURCE_KIND (mirroring job-service's Referral_Count_Source):

- ``unavailable`` (the default): every call raises, so the inactive-candidate
  rule answers 503 rather than listing candidates it could not check.
- ``http``: application-service's Candidate_Activity_Contract v1,
  ``POST /internal/v1/candidate-activity`` with ``X-Internal-Api-Key``.

Any failure is CandidateActivityUnavailableError with a fixed message: httpx
errors embed the request URL, an internal address that must never reach a response.
"""

import logging
import uuid
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Protocol

import httpx
from pydantic import AwareDatetime, BaseModel, ConfigDict, ValidationError

from app.core.config import Settings

logger = logging.getLogger(__name__)

INTERNAL_KEY_HEADER = "X-Internal-Api-Key"
# Candidate_Activity_Contract v1 accepts at most this many account ids per request.
MAX_ACTIVITY_IDS = 100


class CandidateActivityUnavailableError(Exception):
    """The source cannot provide activity dates right now."""


class CandidateActivitySource(Protocol):
    async def last_activity(self, account_ids: Sequence[str]) -> Mapping[str, datetime]: ...


def build_candidate_activity_source(settings: Settings) -> "CandidateActivitySource":
    """Select by CANDIDATE_ACTIVITY_SOURCE_KIND (validated by Settings)."""
    if settings.candidate_activity_source_kind == "http":
        return HttpCandidateActivitySource(
            base_url=settings.application_service_base_url,
            timeout_seconds=settings.candidate_activity_timeout_seconds,
            internal_api_key=settings.application_internal_api_key,
        )
    return UnavailableCandidateActivitySource()


class UnavailableCandidateActivitySource:
    """CANDIDATE_ACTIVITY_SOURCE_KIND=unavailable: no source is configured."""

    async def last_activity(self, account_ids: Sequence[str]) -> Mapping[str, datetime]:
        raise CandidateActivityUnavailableError("no candidate activity source is configured")


class _ActivityRead(BaseModel):
    """Candidate_Activity_Contract v1 response; timestamps must carry a zone."""

    model_config = ConfigDict(extra="ignore")

    last_activity: dict[uuid.UUID, AwareDatetime]


class HttpCandidateActivitySource:
    """CANDIDATE_ACTIVITY_SOURCE_KIND=http: application-service's contract v1."""

    def __init__(
        self,
        *,
        base_url: str,
        timeout_seconds: float,
        internal_api_key: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=base_url, timeout=timeout_seconds, transport=transport
        )
        self._internal_api_key = internal_api_key

    async def aclose(self) -> None:
        await self._http.aclose()

    async def last_activity(self, account_ids: Sequence[str]) -> Mapping[str, datetime]:
        ids: list[uuid.UUID] = []
        for raw in dict.fromkeys(account_ids):
            try:
                ids.append(uuid.UUID(raw))
            except ValueError:
                continue  # not an identity-service account id: it can have no activity
        found: dict[str, datetime] = {}
        for start in range(0, len(ids), MAX_ACTIVITY_IDS):
            found.update(await self._fetch(ids[start : start + MAX_ACTIVITY_IDS]))
        return found

    async def _fetch(self, account_ids: Sequence[uuid.UUID]) -> dict[str, datetime]:
        try:
            response = await self._http.post(
                "/internal/v1/candidate-activity",
                json={"account_ids": [str(i) for i in account_ids]},
                headers={INTERNAL_KEY_HEADER: self._internal_api_key},
            )
        except httpx.HTTPError as exc:
            raise CandidateActivityUnavailableError("application-service request failed") from exc
        if response.status_code == httpx.codes.UNAUTHORIZED:
            logger.error("application-service rejected APPLICATION_INTERNAL_API_KEY")
            raise CandidateActivityUnavailableError("application-service rejected the internal key")
        if response.status_code != httpx.codes.OK:
            raise CandidateActivityUnavailableError(
                "application-service returned an unexpected status"
            )
        try:
            body = _ActivityRead.model_validate_json(response.content)
        except ValidationError as exc:
            raise CandidateActivityUnavailableError(
                "application-service returned an invalid body"
            ) from exc
        asked = set(account_ids)
        return {str(i): when for i, when in body.last_activity.items() if i in asked}
