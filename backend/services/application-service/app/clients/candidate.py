"""Typed client for candidate-service's published contracts.

The only place candidate-service's address is known. application-service never
reads candidate-service's data and never asks it for a note, a one-on-one
write-up or an assessment (12.8).

- ``GET /candidates/me`` with the caller's bearer token: only ``lifecycle_state``
  is parsed; 404 means the caller has no candidate record.
- ``POST /internal/v1/applications/candidates/lookup`` with ``X-Internal-Key``:
  record id, full name and lifecycle state for up to 100 account identifiers
  (``get_candidate_summary`` sends exactly one).
- ``POST /internal/v1/applications/placements`` with ``X-Internal-Key``: the
  Placement_Request (Approved_Active to Placed), idempotent.

Every error message is a fixed string that never carries a URL (13.14).
"""

import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

logger = logging.getLogger(__name__)

INTERNAL_KEY_HEADER = "X-Internal-Key"
# Candidate lookup contract v1: at most this many identifiers per request.
MAX_LOOKUP_IDS = 100
# The only lifecycle state in which a Candidate may create an Application (A2).
APPROVED_ACTIVE = "Approved_Active"


class CandidateUnavailableError(Exception):
    """candidate-service timed out, was unreachable or returned an unexpected response."""


@dataclass(frozen=True)
class LifecycleState:
    """The caller's lifecycle state, as candidate-service reported it."""

    value: str


@dataclass(frozen=True)
class NoRecord:
    """There is no current candidate record for the account."""


@dataclass(frozen=True)
class Unavailable:
    """The contract timed out, was unreachable or answered unexpectedly."""


LifecycleOutcome = LifecycleState | NoRecord | Unavailable


@dataclass(frozen=True)
class CandidateSummary:
    account_identifier: uuid.UUID
    record_id: uuid.UUID
    full_name: str
    lifecycle_state: str


@dataclass(frozen=True)
class PlacementRequest:
    account_identifier: uuid.UUID
    application_id: uuid.UUID
    actor_id: str
    actor_kind: str
    idempotency_key: str


@dataclass(frozen=True)
class Placed:
    """The Candidate was moved from Approved_Active to Placed by this request."""


@dataclass(frozen=True)
class AlreadyPlaced:
    """The Candidate was already Placed; nothing changed."""


@dataclass(frozen=True)
class Conflict:
    """The Candidate is in a state that cannot be placed; never retried (10.8)."""

    current_state: str | None


PlacementOutcome = Placed | AlreadyPlaced | Conflict | NoRecord | Unavailable
# One account's summary (referral-requests 6.5, 8.4). Held in memory only: the
# full name is never stored and never logged (11.3, NFR 2.2).
SummaryOutcome = CandidateSummary | NoRecord | Unavailable


class _CandidateMeSubset(BaseModel):
    model_config = ConfigDict(extra="ignore")

    lifecycle_state: str


class _LookupItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    account_identifier: uuid.UUID
    record_id: uuid.UUID
    full_name: str
    lifecycle_state: str


class _LookupRead(BaseModel):
    model_config = ConfigDict(extra="ignore")

    items: list[_LookupItem]
    not_found: list[uuid.UUID] = []


class _PlacementRead(BaseModel):
    model_config = ConfigDict(extra="ignore")

    lifecycle_state: str
    already_placed: bool


class _PlacementConflict(BaseModel):
    model_config = ConfigDict(extra="ignore")

    current_state: str | None = None


class CandidateClient(Protocol):
    async def get_own_lifecycle(self, credentials: str) -> LifecycleOutcome: ...

    async def lookup_candidates(
        self, account_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, CandidateSummary]:
        """Raises CandidateUnavailableError; unknown accounts are simply absent."""
        ...

    async def get_candidate_summary(self, account_id: uuid.UUID) -> SummaryOutcome:
        """The lookup contract with one id: NoRecord when unknown, Unavailable on failure."""
        ...

    async def request_placement(self, req: PlacementRequest) -> PlacementOutcome: ...


class HttpCandidateClient:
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
        self._internal_key = internal_key

    async def aclose(self) -> None:
        await self._http.aclose()

    async def get_own_lifecycle(self, credentials: str) -> LifecycleOutcome:
        try:
            response = await self._http.get(
                "/candidates/me", headers={"Authorization": f"Bearer {credentials}"}
            )
        except httpx.HTTPError:
            return Unavailable()
        if response.status_code == httpx.codes.NOT_FOUND:
            return NoRecord()
        if response.status_code != httpx.codes.OK:
            return Unavailable()
        try:
            body = _CandidateMeSubset.model_validate_json(response.content)
        except ValidationError:
            return Unavailable()
        return LifecycleState(body.lifecycle_state)

    async def lookup_candidates(
        self, account_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, CandidateSummary]:
        unique = list(dict.fromkeys(account_ids))
        found: dict[uuid.UUID, CandidateSummary] = {}
        for start in range(0, len(unique), MAX_LOOKUP_IDS):
            chunk = unique[start : start + MAX_LOOKUP_IDS]
            try:
                response = await self._http.post(
                    "/internal/v1/applications/candidates/lookup",
                    json={"account_identifiers": [str(i) for i in chunk]},
                    headers=self._headers(),
                )
            except httpx.HTTPError as exc:
                raise CandidateUnavailableError("candidate-service request failed") from exc
            if response.status_code != httpx.codes.OK:
                self._log_key_mismatch(response)
                raise CandidateUnavailableError("candidate-service returned an unexpected status")
            try:
                body = _LookupRead.model_validate_json(response.content)
            except ValidationError as exc:
                raise CandidateUnavailableError(
                    "candidate-service returned an invalid body"
                ) from exc
            for item in body.items:
                found[item.account_identifier] = CandidateSummary(
                    account_identifier=item.account_identifier,
                    record_id=item.record_id,
                    full_name=item.full_name,
                    lifecycle_state=item.lifecycle_state,
                )
        return found

    async def get_candidate_summary(self, account_id: uuid.UUID) -> SummaryOutcome:
        try:
            found = await self.lookup_candidates([account_id])
        except CandidateUnavailableError:
            return Unavailable()
        summary = found.get(account_id)
        return NoRecord() if summary is None else summary

    async def request_placement(self, req: PlacementRequest) -> PlacementOutcome:
        try:
            response = await self._http.post(
                "/internal/v1/applications/placements",
                json={
                    "account_identifier": str(req.account_identifier),
                    "application_id": str(req.application_id),
                    "actor_id": req.actor_id,
                    "actor_kind": req.actor_kind,
                    "idempotency_key": req.idempotency_key,
                },
                headers=self._headers(),
            )
        except httpx.HTTPError:
            return Unavailable()
        if response.status_code == httpx.codes.NOT_FOUND:
            return NoRecord()
        if response.status_code == httpx.codes.CONFLICT:
            try:
                conflict = _PlacementConflict.model_validate_json(response.content)
            except ValidationError:
                return Conflict(current_state=None)
            return Conflict(current_state=conflict.current_state)
        if response.status_code != httpx.codes.OK:
            self._log_key_mismatch(response)
            return Unavailable()
        try:
            body = _PlacementRead.model_validate_json(response.content)
        except ValidationError:
            return Unavailable()
        return AlreadyPlaced() if body.already_placed else Placed()

    def _headers(self) -> dict[str, str]:
        return {INTERNAL_KEY_HEADER: self._internal_key}

    @staticmethod
    def _log_key_mismatch(response: httpx.Response) -> None:
        if response.status_code == httpx.codes.UNAUTHORIZED:
            # The two services disagree on the key: a configuration error, surfaced
            # to callers as unavailable.
            logger.error("candidate-service rejected CANDIDATE_INTERNAL_KEY")
