"""Typed client for application-service's Applied_Jobs_Contract v1 (job-alerts 1.4).

``POST /internal/v1/applied-jobs`` with ``X-Internal-Api-Key``: up to 100 account
ids, each answered with the jobs it has an application on, in any status. The
Alert_Run asks before it lists a job, so a Candidate is never told about a job
they already applied to. Identifiers only travel either way (NFR 2.2).

Every failure is one ``AppliedJobsUnavailableError`` with a fixed message:
httpx errors embed the request URL, an internal address that must not reach a
log line or a response.
"""

from collections.abc import Iterable, Sequence

import httpx
from pydantic import BaseModel, ValidationError

BATCH_SIZE = 100
PATH = "/internal/v1/applied-jobs"

_FAILED = "application-service request failed"
_NOT_CONFIGURED = "application-service internal key is not configured"
_BAD_STATUS = "application-service returned an unexpected status"
_BAD_BODY = "application-service returned an invalid body"


class AppliedJobsUnavailableError(Exception):
    """application-service could not answer; the caller skips that batch for the day."""


class _AppliedJobsRead(BaseModel):
    applied: dict[str, list[str]]


def _batches(ids: Sequence[str]) -> Iterable[Sequence[str]]:
    for start in range(0, len(ids), BATCH_SIZE):
        yield ids[start : start + BATCH_SIZE]


class AppliedJobsClient:
    def __init__(
        self,
        *,
        base_url: str,
        internal_api_key: str | None,
        timeout_seconds: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._key = internal_api_key
        self._http = httpx.AsyncClient(
            base_url=base_url, timeout=timeout_seconds, transport=transport
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def applied_jobs(self, account_ids: Iterable[str]) -> dict[str, set[str]]:
        """The jobs each account applied to; every requested id is in the answer.

        Asked in batches of 100. One failed batch fails the call, so the caller
        never acts on a partial answer.
        """
        unique = list(dict.fromkeys(account_ids))
        if not unique:
            return {}
        if not (self._key or "").strip():
            raise AppliedJobsUnavailableError(_NOT_CONFIGURED)
        applied: dict[str, set[str]] = {}
        for batch in _batches(unique):
            applied.update(await self._batch(batch))
        return applied

    async def _batch(self, account_ids: Sequence[str]) -> dict[str, set[str]]:
        try:
            response = await self._http.post(
                PATH,
                json={"account_ids": list(account_ids)},
                headers={"X-Internal-Api-Key": self._key or ""},
            )
        except httpx.HTTPError as exc:
            raise AppliedJobsUnavailableError(_FAILED) from exc
        if response.status_code != httpx.codes.OK:
            raise AppliedJobsUnavailableError(_BAD_STATUS)
        try:
            read = _AppliedJobsRead.model_validate_json(response.content)
        except ValidationError as exc:
            raise AppliedJobsUnavailableError(_BAD_BODY) from exc
        if set(read.applied) != set(account_ids):
            raise AppliedJobsUnavailableError(_BAD_BODY)
        return {account: set(jobs) for account, jobs in read.applied.items()}
