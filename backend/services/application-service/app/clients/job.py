"""Typed client for job-service's Job_Read_Contract v1.

The only place job-service's address is known. Only the fields in ``JobSnapshot``
are parsed; everything else in the contract is ignored, so additive changes are
compatible (13.2). Nothing fetched here is stored or cached.

- ``GET /internal/v1/jobs/{id}`` with ``X-Internal-Api-Key``; 404 means no such job.
- ``POST /internal/v1/jobs/batch`` with ``{ids}`` (at most 100): ``{items, not_found}``.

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

INTERNAL_KEY_HEADER = "X-Internal-Api-Key"
# Job_Read_Contract v1: the batch read accepts at most this many ids.
MAX_BATCH_IDS = 100


# Job_Read_Contract v1 ``source`` value of a job that carries a referral link.
REFERRAL_SOURCE = "Referral"


class JobUnavailableError(Exception):
    """job-service timed out, was unreachable or returned an unexpected response."""


@dataclass(frozen=True)
class JobSnapshot:
    """What application-service reads of a Job, per request."""

    id: uuid.UUID
    title: str
    company_name: str
    is_open: bool
    application_link: str
    # ``HL_Posted`` or ``Referral``, and the posting Account_Identifier
    # (referral-requests 7.1, 7.4). Required: a missing or mistyped value makes the
    # whole response unavailable, never a default (11.8).
    source: str
    posted_by: uuid.UUID

    @property
    def is_referral(self) -> bool:
        return self.source == REFERRAL_SOURCE


class _JobRead(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: uuid.UUID
    title: str
    company_name: str
    is_open: bool
    application_link: str
    source: str
    posted_by: uuid.UUID

    def to_snapshot(self) -> JobSnapshot:
        return JobSnapshot(
            id=self.id,
            title=self.title,
            company_name=self.company_name,
            is_open=self.is_open,
            application_link=self.application_link,
            source=self.source,
            posted_by=self.posted_by,
        )


class _JobBatchRead(BaseModel):
    model_config = ConfigDict(extra="ignore")

    items: list[_JobRead]
    not_found: list[uuid.UUID] = []


class JobClient(Protocol):
    async def get_job(self, job_id: uuid.UUID) -> JobSnapshot | None:
        """None when job-service reports the id as not found; JobUnavailableError otherwise."""
        ...

    async def get_jobs(self, ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, JobSnapshot]:
        """The jobs job-service knows among ``ids``; unknown ids are simply absent."""
        ...


class HttpJobClient:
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

    async def get_job(self, job_id: uuid.UUID) -> JobSnapshot | None:
        try:
            response = await self._http.get(f"/internal/v1/jobs/{job_id}", headers=self._headers())
        except httpx.HTTPError as exc:
            raise JobUnavailableError("job-service request failed") from exc
        if response.status_code == httpx.codes.NOT_FOUND:
            return None
        self._check_status(response)
        try:
            job = _JobRead.model_validate_json(response.content)
        except ValidationError as exc:
            raise JobUnavailableError("job-service returned an invalid body") from exc
        if job.id != job_id:
            raise JobUnavailableError("job-service returned an unexpected job")
        return job.to_snapshot()

    async def get_jobs(self, ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, JobSnapshot]:
        unique = list(dict.fromkeys(ids))
        found: dict[uuid.UUID, JobSnapshot] = {}
        for start in range(0, len(unique), MAX_BATCH_IDS):
            chunk = unique[start : start + MAX_BATCH_IDS]
            try:
                response = await self._http.post(
                    "/internal/v1/jobs/batch",
                    json={"ids": [str(i) for i in chunk]},
                    headers=self._headers(),
                )
            except httpx.HTTPError as exc:
                raise JobUnavailableError("job-service request failed") from exc
            self._check_status(response)
            try:
                batch = _JobBatchRead.model_validate_json(response.content)
            except ValidationError as exc:
                raise JobUnavailableError("job-service returned an invalid body") from exc
            for item in batch.items:
                found[item.id] = item.to_snapshot()
        return found

    def _headers(self) -> dict[str, str]:
        return {INTERNAL_KEY_HEADER: self._internal_api_key}

    @staticmethod
    def _check_status(response: httpx.Response) -> None:
        if response.status_code == httpx.codes.UNAUTHORIZED:
            # The two services disagree on the key: a configuration error, surfaced
            # to callers as unavailable.
            logger.error("job-service rejected JOB_INTERNAL_API_KEY")
            raise JobUnavailableError("job-service rejected the internal key")
        if response.status_code != httpx.codes.OK:
            raise JobUnavailableError("job-service returned an unexpected status")
