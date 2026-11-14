"""Referral_Count_Source: the only way job-service obtains a Referral_Count.

The count is computed by application-service (applications-external-flow,
spec 8), never here (referrers-and-jobs 13.1). Until spec 8 adds its
implementation, the configured source reports every count as unavailable,
never as zero (13.2).
"""

import uuid
from collections.abc import Mapping, Sequence
from typing import Protocol


class ReferralCountUnavailableError(Exception):
    """The source cannot provide counts right now."""


class ReferralCountSource(Protocol):
    async def get_counts(self, job_ids: Sequence[uuid.UUID]) -> Mapping[uuid.UUID, int]: ...


def build_referral_count_source(kind: str) -> "ReferralCountSource":
    """Select by REFERRAL_COUNT_SOURCE_KIND; only ``unavailable`` exists until spec 8."""
    if kind.strip().lower() == "unavailable":
        return UnavailableReferralCountSource()
    raise ValueError(f"REFERRAL_COUNT_SOURCE_KIND={kind!r} is not known")


class UnavailableReferralCountSource:
    """REFERRAL_COUNT_SOURCE_KIND=unavailable: no application-service implementation yet."""

    async def get_counts(self, job_ids: Sequence[uuid.UUID]) -> Mapping[uuid.UUID, int]:
        raise ReferralCountUnavailableError("no referral count source is configured")
