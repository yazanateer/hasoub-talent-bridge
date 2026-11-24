"""Job source for matching (contract C4), over HTTP or from a fixture file.

The only place the job source is known. ``JOB_SOURCE_KIND=fixture`` serves invented
jobs from ``JOB_FIXTURE_PATH``; ``http`` consumes job-service's Job_Read_Contract v1
(referrers-and-jobs, Requirement 12). Switching is configuration only: scoring, search
and guidance see ``JobRead`` either way.

Contract consumed (``http``), authenticated by ``X-Internal-Api-Key``:

- ``GET /internal/v1/jobs?status=Open&is_open=true&limit=&cursor=`` answers
  ``200 {items: [JobContractRead], next_cursor}``, newest first. There is no
  ``updated_since``: the whole open set is paged, and the caller compares it.
- ``GET /internal/v1/jobs/{id}`` answers one item, 404 for an unknown id, 401 for a
  wrong key. A job id that is not a UUID cannot exist; the 422 job-service gives for it
  is read as "not found".

``revision`` changes whenever any field other than ``updated_at`` changes; it is the
Job input identifier stored on each Match_Result (Requirement 7.4). ``to_job_read``
maps the contract to this service's own ``JobRead``.
"""

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Protocol

import httpx
from pydantic import BaseModel, TypeAdapter, ValidationError

from app.core.config import JOB_SOURCE_KINDS, Settings

# Fixed error messages: httpx errors embed the request URL, an internal address.
_FAILED = "job-service request failed"
_BAD_STATUS = "job-service returned an unexpected status"
_BAD_BODY = "job-service returned an invalid body"
_KEY_REJECTED = "job-service rejected the internal api key"

logger = logging.getLogger(__name__)

OPEN_STATUS = "Open"
CLOSED_STATUS = "Closed"
# job-service never returns more than this many jobs in a page.
CONTRACT_PAGE_SIZE = 100
_PATH = "/internal/v1/jobs"
# ai-matching-service's root, so a relative JOB_FIXTURE_PATH does not depend on
# the process's working directory.
_SERVICE_ROOT = Path(__file__).resolve().parents[2]


class JobServiceUnavailableError(Exception):
    """The job source timed out, was unreachable or returned an unexpected response."""


class JobFixtureError(Exception):
    """The fixture file is missing or does not hold a list of valid jobs."""


class JobRead(BaseModel):
    job_id: str
    version: int
    title: str
    company_name: str
    location: str | None = None
    remote: str | None = None
    employment_type: str | None = None
    seniority: str | None = None
    description: str
    required_skills: list[str] = []
    nice_to_have_skills: list[str] = []
    status: str
    updated_at: datetime


class JobPage(BaseModel):
    items: list[JobRead]
    next_cursor: str | None = None


_JOB_LIST = TypeAdapter(list[JobRead])


class JobContractRead(BaseModel):
    """The fields of job-service's Job_Read_Contract v1 that matching uses.

    Everything else the contract carries (salary, application link, who posted it...)
    is ignored on purpose: it is not matching's data.
    """

    id: str
    title: str
    company_name: str
    location: str | None = None
    is_remote: bool
    employment_type: str | None = None
    seniority: str | None = None
    description: str
    required_skills: list[str] = []
    nice_to_have_skills: list[str] = []
    status: str
    is_open: bool
    revision: int
    updated_at: datetime


class _ContractPage(BaseModel):
    items: list[JobContractRead]
    next_cursor: str | None = None


def to_job_read(job: JobContractRead) -> JobRead:
    """The service's own shape for a contract job.

    ``Open`` means the job accepts candidates now: status Open and not past its expiry
    date. An ``Open`` job past its expiry date (``is_open`` false, awaiting the expiry
    sweep) is ``Closed`` here; ``Paused`` and ``Closed`` stay as they are.
    """
    if job.status == OPEN_STATUS:
        status = OPEN_STATUS if job.is_open else CLOSED_STATUS
    else:
        status = job.status
    return JobRead(
        job_id=job.id,
        version=job.revision,
        title=job.title,
        company_name=job.company_name,
        location=job.location,
        # The contract says only whether the job is remote; "not remote" may be on-site or
        # hybrid, so it is left unstated rather than guessed.
        remote="remote" if job.is_remote else None,
        employment_type=job.employment_type,
        seniority=job.seniority,
        description=job.description,
        required_skills=job.required_skills,
        nice_to_have_skills=job.nice_to_have_skills,
        status=status,
        updated_at=job.updated_at,
    )


class JobClient(Protocol):
    async def list_open_jobs(
        self, *, updated_since: datetime | None, cursor: str | None
    ) -> JobPage: ...

    async def get_job(self, job_id: str) -> JobRead | None: ...


class HttpJobClient:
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
            headers={"X-Internal-Api-Key": internal_key},
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _get(self, path: str, params: dict[str, str] | None = None) -> httpx.Response:
        try:
            response = await self._http.get(path, params=params)
        except httpx.HTTPError as exc:
            raise JobServiceUnavailableError(_FAILED) from exc
        if response.status_code == httpx.codes.UNAUTHORIZED:
            # Not a user error: the two services disagree on the key.
            logger.error("job-service rejected the internal api key; check configuration")
            raise JobServiceUnavailableError(_KEY_REJECTED)
        return response

    async def list_open_jobs(
        self, *, updated_since: datetime | None, cursor: str | None
    ) -> JobPage:
        """One page of the open jobs. ``updated_since`` is not part of the contract, so
        it is not sent: the caller gets every open job and compares versions itself."""
        params = {"status": OPEN_STATUS, "is_open": "true", "limit": str(CONTRACT_PAGE_SIZE)}
        if cursor is not None:
            params["cursor"] = cursor
        response = await self._get(_PATH, params)
        if response.status_code != httpx.codes.OK:
            raise JobServiceUnavailableError(_BAD_STATUS)
        try:
            page = _ContractPage.model_validate_json(response.content)
        except ValidationError as exc:
            raise JobServiceUnavailableError(_BAD_BODY) from exc
        return JobPage(items=[to_job_read(job) for job in page.items], next_cursor=page.next_cursor)

    async def get_job(self, job_id: str) -> JobRead | None:
        response = await self._get(f"{_PATH}/{job_id}")
        if response.status_code in (httpx.codes.NOT_FOUND, httpx.codes.UNPROCESSABLE_ENTITY):
            return None
        if response.status_code != httpx.codes.OK:
            raise JobServiceUnavailableError(_BAD_STATUS)
        try:
            return to_job_read(JobContractRead.model_validate_json(response.content))
        except ValidationError as exc:
            raise JobServiceUnavailableError(_BAD_BODY) from exc


def load_job_fixture(path: str | Path) -> list[JobRead]:
    """Read and validate the invented-jobs file; relative paths resolve from the service root."""
    file = Path(path)
    if not file.is_absolute():
        file = _SERVICE_ROOT / file
    try:
        raw = json.loads(file.read_text(encoding="utf-8"))
        return _JOB_LIST.validate_python(raw)
    except (OSError, ValueError) as exc:  # ValidationError and JSONDecodeError are ValueErrors
        raise JobFixtureError(
            f"JOB_FIXTURE_PATH does not hold a valid job list: {file.name}"
        ) from exc


class FixtureJobClient:
    """Serves the invented jobs of the fixture file in one page; no network (8.2, 8.8)."""

    def __init__(self, path: str | Path) -> None:
        self._jobs = {job.job_id: job for job in load_job_fixture(path)}

    async def list_open_jobs(
        self, *, updated_since: datetime | None, cursor: str | None
    ) -> JobPage:
        if cursor is not None:
            return JobPage(items=[])
        items = [
            job
            for job in self._jobs.values()
            if job.status == OPEN_STATUS
            and (updated_since is None or job.updated_at >= updated_since)
        ]
        return JobPage(items=sorted(items, key=lambda job: (job.updated_at, job.job_id)))

    async def get_job(self, job_id: str) -> JobRead | None:
        return self._jobs.get(job_id)


def build_job_client(settings: Settings) -> JobClient:
    """Job source selected by JOB_SOURCE_KIND; an unknown kind fails startup (8.6)."""
    if settings.job_source_kind == "fixture":
        return FixtureJobClient(settings.job_fixture_path)
    if settings.job_source_kind == "http":
        return HttpJobClient(
            base_url=settings.job_service_base_url,
            timeout_seconds=settings.candidate_client_timeout_seconds,
            internal_key=settings.job_service_internal_api_key,
        )
    names = ", ".join(repr(kind) for kind in JOB_SOURCE_KINDS)
    raise ValueError(f"Unknown JOB_SOURCE_KIND {settings.job_source_kind!r}; supported: {names}")
