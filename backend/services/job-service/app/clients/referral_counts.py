"""Referral_Count_Source: the only way job-service obtains a Referral_Count.

The count is computed by application-service (applications-external-flow,
spec 8), never here (referrers-and-jobs 13.1). Two kinds, selected by
REFERRAL_COUNT_SOURCE_KIND:

- ``unavailable`` (the default): every count is reported as unavailable, never
  as zero (13.2).
- ``http``: application-service's Referral_Count_Contract v1,
  ``POST /internal/v1/referral-counts`` with ``X-Internal-Api-Key``.

Any failure is ReferralCountUnavailableError, so a Referrer sees "unavailable"
and never a wrong number. Error messages are fixed strings: httpx errors embed
the request URL, an internal address that must never reach a response.
"""

import logging
import uuid
from collections.abc import Mapping, Sequence
from typing import Protocol

import httpx
from pydantic import BaseModel, ConfigDict, StrictInt, ValidationError

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

INTERNAL_KEY_HEADER = "X-Internal-Api-Key"
# Referral_Count_Contract v1 accepts at most this many job ids per request.
MAX_COUNT_IDS = 100


class ReferralCountUnavailableError(Exception):
    """The source cannot provide counts right now."""


class ReferralCountSource(Protocol):
    async def get_counts(self, job_ids: Sequence[uuid.UUID]) -> Mapping[uuid.UUID, int]: ...


def build_referral_count_source(
    kind: str, settings: Settings | None = None
) -> "ReferralCountSource":
    """Select by REFERRAL_COUNT_SOURCE_KIND; an unknown value fails startup."""
    name = kind.strip().lower()
    if name == "unavailable":
        return UnavailableReferralCountSource()
    if name == "http":
        settings = settings or get_settings()
        return HttpReferralCountSource(
            base_url=settings.application_service_base_url,
            timeout_seconds=settings.referral_count_timeout_seconds,
            internal_api_key=settings.application_internal_api_key,
        )
    raise ValueError(f"REFERRAL_COUNT_SOURCE_KIND={kind!r} is not known")


class UnavailableReferralCountSource:
    """REFERRAL_COUNT_SOURCE_KIND=unavailable: no source is configured."""

    async def get_counts(self, job_ids: Sequence[uuid.UUID]) -> Mapping[uuid.UUID, int]:
        raise ReferralCountUnavailableError("no referral count source is configured")


class _CountsRead(BaseModel):
    """Referral_Count_Contract v1 response. Strict integers: ``"3"`` or ``3.0`` is invalid."""

    model_config = ConfigDict(extra="ignore")

    counts: dict[uuid.UUID, StrictInt]


class HttpReferralCountSource:
    """REFERRAL_COUNT_SOURCE_KIND=http: application-service's Referral_Count_Contract v1."""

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

    async def get_counts(self, job_ids: Sequence[uuid.UUID]) -> Mapping[uuid.UUID, int]:
        unique = list(dict.fromkeys(job_ids))
        counts: dict[uuid.UUID, int] = {}
        for start in range(0, len(unique), MAX_COUNT_IDS):
            chunk = unique[start : start + MAX_COUNT_IDS]
            counts.update(await self._fetch(chunk))
        return counts

    async def _fetch(self, job_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, int]:
        try:
            response = await self._http.post(
                "/internal/v1/referral-counts",
                json={"job_ids": [str(i) for i in job_ids]},
                headers={INTERNAL_KEY_HEADER: self._internal_api_key},
            )
        except httpx.HTTPError as exc:
            raise ReferralCountUnavailableError("application-service request failed") from exc
        if response.status_code == httpx.codes.UNAUTHORIZED:
            # The two services disagree on the key: a configuration error.
            logger.error("application-service rejected APPLICATION_INTERNAL_API_KEY")
            raise ReferralCountUnavailableError("application-service rejected the internal key")
        if response.status_code != httpx.codes.OK:
            raise ReferralCountUnavailableError("application-service returned an unexpected status")
        try:
            body = _CountsRead.model_validate_json(response.content)
        except ValidationError as exc:
            raise ReferralCountUnavailableError(
                "application-service returned an invalid body"
            ) from exc
        # Never a wrong number: every requested id must be present and non-negative.
        if any(i not in body.counts or body.counts[i] < 0 for i in job_ids):
            raise ReferralCountUnavailableError("application-service returned an invalid count")
        return {i: body.counts[i] for i in job_ids}
