"""ai-matching-service's Normalization contract (external-job-feed 10.1, 10.11, 22.1).

``POST /internal/v1/jobs/normalize`` with ``X-Internal-Api-Key``
(JOB_NORMALIZATION_INTERNAL_API_KEY). One External_Job_Version per request: its
title, location text and source content, and nothing else (18.4). This is the
only call the External_Job_Feed makes to another service.

Two kinds, selected by JOB_NORMALIZATION_CLIENT_KIND:

- ``unavailable`` (the default): every call raises, so every version stays
  Pending and job-service runs with no AI service;
- ``http``: the contract above.

A timeout, connection error, non-200 answer or a body that fails
``NormalizedJobRead`` raises one of the two errors below with a fixed message:
httpx errors embed the internal request URL, and a peer body may echo input, so
neither ever reaches a message or a log.
"""

import logging
import uuid
from typing import Protocol

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.config import Settings

logger = logging.getLogger(__name__)

INTERNAL_KEY_HEADER = "X-Internal-Api-Key"
NORMALIZE_PATH = "/internal/v1/jobs/normalize"


class EvidenceSpanRead(BaseModel):
    model_config = ConfigDict(extra="ignore")

    start: int = Field(ge=0)
    end: int = Field(ge=0)


class NormalizedFieldRead(BaseModel):
    model_config = ConfigDict(extra="ignore")

    value: str | None
    evidence: EvidenceSpanRead | None
    confidence: float = Field(ge=0, le=1)
    warnings: list[str] = []


class NormalizedJobRead(BaseModel):
    """Mirrors ai-matching-service's ``NormalizedJobOut`` (contract v1). Unknown fields
    are ignored, so an additive change on the producer side stays compatible."""

    model_config = ConfigDict(extra="ignore")

    title: NormalizedFieldRead
    company: NormalizedFieldRead
    location: NormalizedFieldRead
    workplace_type: NormalizedFieldRead
    employment_type: NormalizedFieldRead
    seniority: NormalizedFieldRead
    description: NormalizedFieldRead
    skills: list[NormalizedFieldRead]
    requirements: list[NormalizedFieldRead]
    preferred_qualifications: list[NormalizedFieldRead]
    closing_date: NormalizedFieldRead
    warnings: list[str] = []


class NormalizeJobRequest(BaseModel):
    """What job-service sends: one version's text, mirroring ``NormalizeJobIn``."""

    model_config = ConfigDict(extra="forbid")

    external_job_version_id: uuid.UUID
    title: str
    location_text: str
    source_content: str
    language_hint: str | None = None


class NormalizationUnavailableError(Exception):
    """ai-matching-service is unreachable, slow, refused the key or is not configured."""


class NormalizationNotConfiguredError(NormalizationUnavailableError):
    """JOB_NORMALIZATION_CLIENT_KIND=unavailable: there is no AI service to call, so
    a version stays ``Pending`` and uses up none of its attempts."""


class NormalizationInvalidResponseError(Exception):
    """ai-matching-service answered with a body that is not a valid Normalized_Job."""


class AiMatchingNormalizationClient(Protocol):
    async def normalize(
        self,
        *,
        external_job_version_id: uuid.UUID,
        title: str,
        location_text: str,
        source_content: str,
        language_hint: str | None,
    ) -> NormalizedJobRead: ...


class UnavailableNormalizationClient:
    """JOB_NORMALIZATION_CLIENT_KIND=unavailable: no AI service is configured."""

    async def normalize(
        self,
        *,
        external_job_version_id: uuid.UUID,
        title: str,
        location_text: str,
        source_content: str,
        language_hint: str | None,
    ) -> NormalizedJobRead:
        raise NormalizationNotConfiguredError("no normalization service is configured")

    async def aclose(self) -> None:
        return None


class HttpAiMatchingNormalizationClient:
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

    async def normalize(
        self,
        *,
        external_job_version_id: uuid.UUID,
        title: str,
        location_text: str,
        source_content: str,
        language_hint: str | None,
    ) -> NormalizedJobRead:
        request = NormalizeJobRequest(
            external_job_version_id=external_job_version_id,
            title=title,
            location_text=location_text,
            source_content=source_content,
            language_hint=language_hint,
        )
        try:
            response = await self._http.post(
                NORMALIZE_PATH,
                json=request.model_dump(mode="json"),
                headers={INTERNAL_KEY_HEADER: self._internal_api_key},
            )
        except httpx.TimeoutException as exc:
            raise NormalizationUnavailableError("normalization timed out") from exc
        except httpx.HTTPError as exc:
            raise NormalizationUnavailableError("normalization request failed") from exc
        if response.status_code == httpx.codes.UNAUTHORIZED:
            logger.error("ai-matching-service rejected JOB_NORMALIZATION_INTERNAL_API_KEY")
            raise NormalizationUnavailableError("normalization refused the internal key")
        if response.status_code != httpx.codes.OK:
            raise NormalizationUnavailableError("normalization returned an unexpected status")
        try:
            return NormalizedJobRead.model_validate_json(response.content)
        except ValidationError as exc:
            raise NormalizationInvalidResponseError(
                "normalization returned an invalid body"
            ) from exc


def build_normalization_client(
    settings: Settings,
) -> HttpAiMatchingNormalizationClient | UnavailableNormalizationClient:
    """Select by JOB_NORMALIZATION_CLIENT_KIND (checked at start-up)."""
    if settings.job_normalization_client_kind.strip().lower() == "http":
        return HttpAiMatchingNormalizationClient(
            base_url=settings.ai_matching_service_base_url,
            timeout_seconds=settings.ai_matching_client_timeout_seconds,
            internal_api_key=settings.job_normalization_internal_api_key,
        )
    return UnavailableNormalizationClient()
