"""Typed client for candidate-service's own-lifecycle contract.

``GET /candidates/me`` with the caller's bearer token. Only ``lifecycle_state``
is parsed; the rest of the body is discarded (referrers-and-jobs 17.6). A 404
means the caller has no Candidate_Record.
"""

from dataclasses import dataclass
from typing import Protocol

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError


class CandidateUnavailableError(Exception):
    """candidate-service timed out, was unreachable or returned an unexpected response."""


class CandidateUnauthenticatedError(Exception):
    """candidate-service rejected the caller's credentials."""


@dataclass(frozen=True)
class LifecycleState:
    """The caller's lifecycle state, as candidate-service reported it."""

    value: str


@dataclass(frozen=True)
class NoRecord:
    """The caller has no Candidate_Record."""


@dataclass(frozen=True)
class Unavailable:
    """The contract timed out, was unreachable or answered unexpectedly."""


LifecycleOutcome = LifecycleState | NoRecord | Unavailable


class _CandidateMeSubset(BaseModel):
    model_config = ConfigDict(extra="ignore")

    lifecycle_state: str


class CandidateClient(Protocol):
    async def get_own_lifecycle(self, credentials: str) -> LifecycleOutcome: ...


class HttpCandidateClient:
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
