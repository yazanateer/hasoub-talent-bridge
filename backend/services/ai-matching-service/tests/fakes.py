"""Fakes for candidate-service, identity-service, the job source and the OCR engine."""

from collections.abc import AsyncIterator, Callable, Iterable, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import date, datetime
from typing import Any

from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.applications import AppliedJobsUnavailableError
from app.clients.candidate import (
    CandidateServiceUnavailableError,
    FileFetchError,
    TimelineEventOut,
    TimelineEventRejectedError,
)
from app.clients.candidate_profiles import EligibleProfile, ProfilePage
from app.clients.identity import (
    Contact,
    IdentityUnauthenticatedError,
    IdentityUnavailableError,
    UnrecognizedRoleError,
)
from app.clients.jobs import JobPage, JobRead
from app.clients.notes import AiUsableNote, NotesRead, notes_fingerprint
from app.services.embeddings import LocalEmbeddingClient
from app.services.session import Role, Session


class FakeCandidateService:
    def __init__(self, files: dict[str, bytes] | None = None) -> None:
        self.files = files or {}
        self.reports: list[tuple[str, int, str]] = []
        # matching-and-scoring C6 override events, as delivered.
        self.timeline_events: list[TimelineEventOut] = []
        # False makes C6 unavailable; True in timeline_rejected makes it refuse (4xx).
        self.timeline_available = True
        self.timeline_rejected = False
        self.timeline_attempts = 0

    async def fetch_original_file(self, file_url: str) -> bytes:
        if file_url not in self.files:
            raise FileFetchError("the CV file could not be fetched")
        return self.files[file_url]

    async def report_status(
        self, *, callback_url: str, cv_version_id: str, attempt: int, parse_status: str
    ) -> None:
        self.reports.append((cv_version_id, attempt, parse_status))

    async def post_timeline_event(self, event: TimelineEventOut) -> None:
        self.timeline_attempts += 1
        if not self.timeline_available:
            raise CandidateServiceUnavailableError("candidate-service request failed")
        if self.timeline_rejected:
            raise TimelineEventRejectedError("candidate-service refused the timeline event")
        # The owner is idempotent on the key: a repeat writes nothing new.
        if all(e.idempotency_key != event.idempotency_key for e in self.timeline_events):
            self.timeline_events.append(event)


class FakeOcr:
    def __init__(self, text: str = "") -> None:
        self.text = text

    def image_to_text(self, image: Image.Image) -> str:
        return self.text


def sessions_for(db: AsyncSession) -> Callable[[], AbstractAsyncContextManager[AsyncSession]]:
    """A session factory handing out the test session without closing it."""

    @asynccontextmanager
    async def factory() -> AsyncIterator[AsyncSession]:
        yield db

    return factory


class FakeIdentity:
    """An IdentityClient that resolves known tokens; every other token is rejected.

    ``available=False`` makes identity-service unreachable; a token listed in
    ``unknown_role_tokens`` resolves to an account whose role is not recognized.
    """

    def __init__(self, sessions: dict[str, Session] | None = None) -> None:
        self.sessions = sessions or {
            "admin-token": Session(account_identifier="acc-admin", role=Role.HL_ADMIN),
            "candidate-token": Session(account_identifier="acc-candidate", role=Role.CANDIDATE),
            "referrer-token": Session(account_identifier="acc-referrer", role=Role.REFERRER),
        }
        self.available = True
        self.unknown_role_tokens: set[str] = set()
        self.calls: list[str] = []
        # job-alerts: the internal contact read. An account not listed is 404.
        self.contacts: dict[str, Contact] = {}
        self.contact_calls: list[str] = []

    async def resolve_session(self, credentials: str) -> Session:
        self.calls.append(credentials)
        if not self.available:
            raise IdentityUnavailableError("identity-service request failed")
        if credentials in self.unknown_role_tokens:
            raise UnrecognizedRoleError("identity-service returned an unknown role")
        if credentials not in self.sessions:
            raise IdentityUnauthenticatedError("identity-service rejected the credentials")
        return self.sessions[credentials]

    async def get_contact(self, account_identifier: str) -> Contact | None:
        self.contact_calls.append(account_identifier)
        if not self.available:
            raise IdentityUnavailableError("identity-service request failed")
        return self.contacts.get(account_identifier)


class FakeAppliedJobs:
    """application-service's applied-jobs contract (job-alerts 1.4), in memory.

    ``applied`` maps an account to the jobs it applied to; every asked account is
    answered, empty when it applied to none. ``available=False`` fails every call.
    """

    def __init__(self) -> None:
        self.applied: dict[str, set[str]] = {}
        self.available = True
        self.calls: list[list[str]] = []

    async def applied_jobs(self, account_ids: Iterable[str]) -> dict[str, set[str]]:
        asked = list(dict.fromkeys(account_ids))
        self.calls.append(asked)
        if not self.available:
            raise AppliedJobsUnavailableError("application-service request failed")
        return {account: set(self.applied.get(account, set())) for account in asked}


class FakeCandidateWorld:
    """A stand-in for candidate-service as ai-matching-service can reach it.

    It holds profiles, AI-usable notes and human-only notes, like the real owner.
    ``profiles`` and ``notes`` are the two typed clients; neither has any way to
    read ``human_only``, which is exactly the property the isolation tests prove.
    """

    def __init__(self) -> None:
        self.records: dict[str, EligibleProfile] = {}
        self.ai_usable: dict[str, list[AiUsableNote]] = {}
        self.human_only: dict[str, list[str]] = {}
        self.page_size = 2
        self.profiles = _FakeProfiles(self)
        self.notes = _FakeNotes(self)


class _FakeProfiles:
    def __init__(self, world: FakeCandidateWorld) -> None:
        self._world = world
        self.list_calls: list[tuple[datetime | None, str | None]] = []

    async def list_profiles(self, *, since: datetime | None, cursor: str | None) -> ProfilePage:
        self.list_calls.append((since, cursor))
        items = sorted(self._world.records.values(), key=lambda p: (p.updated_at, p.record_id))
        if since is not None:
            items = [item for item in items if item.updated_at >= since]
        start = int(cursor or 0)
        end = start + self._world.page_size
        return ProfilePage(
            items=items[start:end], next_cursor=str(end) if end < len(items) else None
        )

    async def get_profile(self, record_id: str) -> EligibleProfile | None:
        return self._world.records.get(record_id)


class _FakeNotes:
    def __init__(self, world: FakeCandidateWorld) -> None:
        self._world = world

    async def ai_usable_notes(self, record_id: str) -> NotesRead:
        notes = tuple(self._world.ai_usable.get(record_id, []))
        return NotesRead(record_id=record_id, notes=notes, fingerprint=notes_fingerprint(notes))


class FakeJobs:
    def __init__(self, jobs: list[JobRead] | None = None) -> None:
        self.jobs = {job.job_id: job for job in jobs or []}
        self.page_size = 2

    async def list_open_jobs(
        self, *, updated_since: datetime | None, cursor: str | None
    ) -> JobPage:
        items = sorted(
            (job for job in self.jobs.values() if job.status == "Open"),
            key=lambda job: (job.updated_at, job.job_id),
        )
        if updated_since is not None:
            items = [job for job in items if job.updated_at >= updated_since]
        start = int(cursor or 0)
        end = start + self.page_size
        return JobPage(items=items[start:end], next_cursor=str(end) if end < len(items) else None)

    async def get_job(self, job_id: str) -> JobRead | None:
        return self.jobs.get(job_id)


class RecordingEmbeddings:
    """An embedding client that keeps every text it was asked to embed."""

    def __init__(self, dimension: int = 1024) -> None:
        self._client = LocalEmbeddingClient(dimension)
        self.inputs: list[str] = []
        self.ids: list[dict[str, str | None]] = []

    async def embed(
        self,
        texts: list[str],
        *,
        record_id: str | None = None,
        job_id: str | None = None,
        query: str | None = None,
    ) -> list[list[float]]:
        self.inputs.extend(texts)
        self.ids.append({"record_id": record_id, "job_id": job_id})
        return await self._client.embed(texts)


class RecordingSender:
    """The job-alert sender, in memory: records each Job_Alert, or fails on demand.

    ``fail`` lists accounts whose send fails (5.2). Each record is what the email
    would list: the account, the day, the jobs in order and the "more" count.
    """

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []
        self.fail: set[str] = set()

    async def send(
        self,
        *,
        account_identifier: str,
        business_date: date,
        contact: Contact,
        jobs: Sequence[Any],
        more_count: int,
    ) -> bool:
        if account_identifier in self.fail:
            return False
        self.sent.append(
            {
                "account": account_identifier,
                "day": business_date,
                "email": contact.email,
                "jobs": [job.job_id for job in jobs],
                "more": more_count,
            }
        )
        return True
