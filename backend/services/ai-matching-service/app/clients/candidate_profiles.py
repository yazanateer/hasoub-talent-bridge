"""Typed client for candidate-service's eligible-profiles contract (C1).

The only place the profiles contract's address is known. ai-matching-service
never reads candidate-service's database: a Candidate_Snapshot is filled only
from what this client returns (matching-and-scoring, design "Data ownership").

Contract consumed, with the shared ``X-Internal-Key`` header:

- ``GET /internal/matching/profiles?since=&cursor=&limit=`` answers ``200
  {items: [EligibleProfile], next_cursor}``; ``next_cursor`` is null on the last
  page.
- ``GET /internal/matching/profiles/{record_id}`` answers one item, or 404 when
  the record is unknown, not current or erased.

An item carries no contact field, and ``facts_version_id`` / ``facts`` are null
until the candidate has Confirmed a CV version (Requirement 5.9). The models here
declare no contact field either, so one sent by mistake is dropped on parsing.
"""

import logging
from datetime import datetime
from typing import Any, Protocol

import httpx
from pydantic import BaseModel, ValidationError

from app.clients.candidate import CandidateServiceUnavailableError

logger = logging.getLogger(__name__)

# Fixed error messages: httpx errors embed the request URL, an internal address.
_FAILED = "candidate-service request failed"
_BAD_STATUS = "candidate-service returned an unexpected status"
_BAD_BODY = "candidate-service returned an invalid body"
_KEY_REJECTED = "candidate-service rejected the internal service key"

# Page size requested on C1; the contract's upper bound.
PROFILE_PAGE_SIZE = 200


class ProfileFields(BaseModel):
    """The registration-profile slice of C1; no contact data."""

    full_name: str
    location: str
    years_experience: int
    desired_title: str | None = None
    key_skills: list[str] = []
    preferred_languages: list[str] = []
    summary: str | None = None


class EligibleProfile(BaseModel):
    record_id: str
    account_identifier: str
    lifecycle_state: str
    facts_version_id: str | None = None
    profile: ProfileFields
    facts: dict[str, Any] | None = None
    updated_at: datetime


class ProfilePage(BaseModel):
    items: list[EligibleProfile]
    next_cursor: str | None = None


class CandidateProfileClient(Protocol):
    async def list_profiles(self, *, since: datetime | None, cursor: str | None) -> ProfilePage: ...

    async def get_profile(self, record_id: str) -> EligibleProfile | None: ...


class HttpCandidateProfileClient:
    def __init__(
        self,
        *,
        base_url: str,
        timeout_seconds: float,
        internal_key: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=base_url,
            timeout=timeout_seconds,
            transport=transport,
            headers={"X-Internal-Key": internal_key},
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _get(self, path: str, params: dict[str, str | int] | None = None) -> httpx.Response:
        try:
            response = await self._http.get(path, params=params)
        except httpx.HTTPError as exc:
            raise CandidateServiceUnavailableError(_FAILED) from exc
        if response.status_code == httpx.codes.UNAUTHORIZED:
            # Not a user error: the two services disagree on INTERNAL_SERVICE_KEY.
            logger.error("candidate-service rejected the internal service key; check configuration")
            raise CandidateServiceUnavailableError(_KEY_REJECTED)
        return response

    async def list_profiles(self, *, since: datetime | None, cursor: str | None) -> ProfilePage:
        params: dict[str, str | int] = {"limit": PROFILE_PAGE_SIZE}
        if since is not None:
            params["since"] = since.isoformat()
        if cursor is not None:
            params["cursor"] = cursor
        response = await self._get("/internal/matching/profiles", params)
        if response.status_code != httpx.codes.OK:
            raise CandidateServiceUnavailableError(_BAD_STATUS)
        try:
            return ProfilePage.model_validate_json(response.content)
        except ValidationError as exc:
            raise CandidateServiceUnavailableError(_BAD_BODY) from exc

    async def get_profile(self, record_id: str) -> EligibleProfile | None:
        response = await self._get(f"/internal/matching/profiles/{record_id}")
        if response.status_code == httpx.codes.NOT_FOUND:
            return None
        if response.status_code != httpx.codes.OK:
            raise CandidateServiceUnavailableError(_BAD_STATUS)
        try:
            return EligibleProfile.model_validate_json(response.content)
        except ValidationError as exc:
            raise CandidateServiceUnavailableError(_BAD_BODY) from exc
