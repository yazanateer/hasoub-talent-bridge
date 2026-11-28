"""Job_Application_Count_Source: interested and submitted counts per job
(admin-dashboard-and-analytics 2.3, 5.2, 5.3, 7.5, 7.6).

Computed by application-service, never here. Two kinds, selected by
JOB_APPLICATION_COUNT_SOURCE_KIND, with the failure model of
``referral_counts.py``:

- ``unavailable`` (the default): every call raises; the Jobs view shows no
  counts and the no-interest rule answers 503, never a zero it does not know.
- ``http``: application-service's Job_Application_Count_Contract v1,
  ``POST /internal/v1/job-application-counts`` with ``X-Internal-Api-Key``.

Error messages are fixed strings: httpx errors embed the internal request URL.
"""

import logging
import uuid
from collections.abc import Mapping, Sequence
from typing import Protocol

import httpx
from pydantic import BaseModel, ConfigDict, NonNegativeInt, ValidationError

from app.core.config import Settings

logger = logging.getLogger(__name__)

INTERNAL_KEY_HEADER = "X-Internal-Api-Key"
# Job_Application_Count_Contract v1 accepts at most this many job ids per request.
MAX_COUNT_IDS = 100


class JobApplicationCounts(BaseModel):
    """Per job: applications not Stale, and of those the submitted ones."""

    model_config = ConfigDict(extra="ignore", strict=True)

    interested: NonNegativeInt
    submitted: NonNegativeInt


class JobApplicationCountUnavailableError(Exception):
    """The source cannot provide counts right now."""


class JobApplicationCountSource(Protocol):
    async def get_counts(
        self, job_ids: Sequence[uuid.UUID]
    ) -> Mapping[uuid.UUID, JobApplicationCounts]: ...


def build_job_application_count_source(settings: Settings) -> "JobApplicationCountSource":
    """Select by JOB_APPLICATION_COUNT_SOURCE_KIND (checked by check_settings)."""
    if settings.job_application_count_source_kind.strip().lower() == "http":
        return HttpJobApplicationCountSource(
            base_url=settings.application_service_base_url,
            timeout_seconds=settings.job_application_count_timeout_seconds,
            internal_api_key=settings.application_internal_api_key,
        )
    return UnavailableJobApplicationCountSource()


class UnavailableJobApplicationCountSource:
    """JOB_APPLICATION_COUNT_SOURCE_KIND=unavailable: no source is configured."""

    async def get_counts(
        self, job_ids: Sequence[uuid.UUID]
    ) -> Mapping[uuid.UUID, JobApplicationCounts]:
        raise JobApplicationCountUnavailableError("no job application count source is configured")


class _CountsRead(BaseModel):
    model_config = ConfigDict(extra="ignore")

    counts: dict[uuid.UUID, JobApplicationCounts]


class HttpJobApplicationCountSource:
    """JOB_APPLICATION_COUNT_SOURCE_KIND=http: application-service's contract v1."""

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

    async def get_counts(
        self, job_ids: Sequence[uuid.UUID]
    ) -> Mapping[uuid.UUID, JobApplicationCounts]:
        unique = list(dict.fromkeys(job_ids))
        counts: dict[uuid.UUID, JobApplicationCounts] = {}
        for start in range(0, len(unique), MAX_COUNT_IDS):
            counts.update(await self._fetch(unique[start : start + MAX_COUNT_IDS]))
        return counts

    async def _fetch(self, job_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, JobApplicationCounts]:
        try:
            response = await self._http.post(
                "/internal/v1/job-application-counts",
                json={"job_ids": [str(i) for i in job_ids]},
                headers={INTERNAL_KEY_HEADER: self._internal_api_key},
            )
        except httpx.HTTPError as exc:
            raise JobApplicationCountUnavailableError("application-service request failed") from exc
        if response.status_code == httpx.codes.UNAUTHORIZED:
            logger.error("application-service rejected APPLICATION_INTERNAL_API_KEY")
            raise JobApplicationCountUnavailableError(
                "application-service rejected the internal key"
            )
        if response.status_code != httpx.codes.OK:
            raise JobApplicationCountUnavailableError(
                "application-service returned an unexpected status"
            )
        try:
            body = _CountsRead.model_validate_json(response.content)
        except ValidationError as exc:
            raise JobApplicationCountUnavailableError(
                "application-service returned an invalid body"
            ) from exc
        # Never a wrong number: every requested id must be answered.
        if any(i not in body.counts for i in job_ids):
            raise JobApplicationCountUnavailableError(
                "application-service returned an incomplete answer"
            )
        return {i: body.counts[i] for i in job_ids}
