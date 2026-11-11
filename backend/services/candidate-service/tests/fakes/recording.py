"""Recording fakes for candidate-file-and-admin-notes.

Every outbound seam of candidate-service has a fake here that records what it was
given, so the isolation tests (Requirements 6.8, 6.9) can assert that no captured
payload contains a human-only note body. Failures are injectable per seam.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import httpx

from app.clients.ai_matching import (
    AiMatchingUnavailableError,
    ErasureAck,
    ErasureRequest,
    ParseAccepted,
    ParseRequest,
    ProfileConfirmedEvent,
    StructuredExtraction,
)
from app.clients.identity import (
    IdentityUnauthenticatedError,
    IdentityUnavailableError,
    ResolvedRecipient,
)
from app.services.object_storage import ObjectNotFound
from app.services.session import Session


class RecordingAiMatching:
    """An AiMatchingClient that records every call; ``available=False`` fails them all."""

    def __init__(self, *, available: bool = True) -> None:
        self.available = available
        self.parse_requests: list[ParseRequest] = []
        self.extraction_requests: list[str] = []
        self.erasure_requests: list[ErasureRequest] = []
        # matching-and-scoring C3 notifications; identifiers only.
        self.profile_events: list[ProfileConfirmedEvent] = []

    @property
    def call_count(self) -> int:
        return (
            len(self.parse_requests)
            + len(self.extraction_requests)
            + len(self.erasure_requests)
            + len(self.profile_events)
        )

    def payloads(self) -> list[str]:
        """Every request this fake received, serialized, for marker searches."""
        calls = [*self.parse_requests, *self.erasure_requests, *self.profile_events]
        return [c.model_dump_json() for c in calls] + list(self.extraction_requests)

    def _check(self) -> None:
        if not self.available:
            raise AiMatchingUnavailableError("ai-matching-service request failed")

    async def request_parse(self, req: ParseRequest) -> ParseAccepted:
        self.parse_requests.append(req)
        self._check()
        return ParseAccepted(cv_version_id=req.cv_version_id, parse_status="Parsing")

    async def get_structured_extraction(self, cv_version_id: str) -> StructuredExtraction:
        self.extraction_requests.append(cv_version_id)
        self._check()
        return StructuredExtraction(cv_version_id=cv_version_id, fields=[])

    async def erase_artifacts(self, req: ErasureRequest) -> ErasureAck:
        self.erasure_requests.append(req)
        self._check()
        return ErasureAck(erasure_id=req.erasure_id, erased_cv_version_ids=req.cv_version_ids)

    async def notify_profile_confirmed(
        self, *, record_id: uuid.UUID, facts_version_id: uuid.UUID, occurred_at: datetime
    ) -> None:
        self.profile_events.append(
            ProfileConfirmedEvent(
                record_id=str(record_id),
                facts_version_id=str(facts_version_id),
                occurred_at=occurred_at,
            )
        )
        self._check()


class RecordingObjectStore:
    """An ObjectStore in memory with injectable ``delete`` and ``exists`` failures."""

    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}
        self.deleted: list[str] = []
        self.fail_delete: set[str] = set()
        self.fail_exists: set[str] = set()

    async def put(self, *, key: str, data: bytes, content_type: str) -> str:
        self.objects[key] = (data, content_type)
        return key

    async def presigned_url(self, *, ref: str, ttl_seconds: int) -> str:
        return f"/cv-files/{ref}?ttl={ttl_seconds}&signature=fake"

    async def open(self, *, ref: str) -> bytes:
        if ref not in self.objects:
            raise ObjectNotFound(ref)
        return self.objects[ref][0]

    async def delete(self, *, ref: str) -> None:
        if ref in self.fail_delete:
            raise OSError("injected storage delete failure")
        self.deleted.append(ref)
        self.objects.pop(ref, None)

    async def exists(self, *, ref: str) -> bool:
        if ref in self.fail_exists:
            raise OSError("injected storage exists failure")
        return ref in self.objects


@dataclass(frozen=True)
class ErasureNotice:
    contact_email: str
    locale: str | None
    deletion_request_id: str


class RecordingNotifier:
    """A Notifier that records each notice; ``fail`` makes every call raise."""

    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.declines: list[tuple[str, str]] = []
        self.erasures: list[ErasureNotice] = []

    async def notify_decline(self, *, account_id: str, message: str) -> None:
        if self.fail:
            raise RuntimeError("injected notifier failure")
        self.declines.append((account_id, message))

    async def notify_erasure_completed(
        self, *, contact_email: str, locale: str | None, deletion_request_id: str
    ) -> None:
        if self.fail:
            raise RuntimeError("injected notifier failure")
        self.erasures.append(ErasureNotice(contact_email, locale, deletion_request_id))


class StubIdentityClient:
    """An IdentityClient answering from a token map; ``available=False`` is an outage."""

    def __init__(
        self,
        sessions: dict[str, Session] | None = None,
        recipients: dict[str, ResolvedRecipient] | None = None,
        *,
        available: bool = True,
    ) -> None:
        self.sessions = dict(sessions or {})
        self.recipients = dict(recipients or {})
        self.available = available
        self.calls: list[str] = []

    async def resolve_session(self, credentials: str) -> Session:
        self.calls.append(f"resolve_session:{credentials}")
        if not self.available:
            raise IdentityUnavailableError("identity-service request failed")
        session = self.sessions.get(credentials)
        if session is None:
            raise IdentityUnauthenticatedError("identity-service rejected the credentials")
        return session

    async def get_recipient(self, credentials: str, account_id: str) -> ResolvedRecipient:
        self.calls.append(f"get_recipient:{account_id}")
        if not self.available:
            raise IdentityUnavailableError("identity-service request failed")
        return self.recipients.get(account_id, ResolvedRecipient(email="", locale="en"))


@dataclass
class FixedClock:
    """A Clock that returns ``now`` until advanced."""

    now: datetime

    def __call__(self) -> datetime:
        return self.now

    def advance(self, delta: timedelta) -> None:
        self.now = self.now + delta


@dataclass
class CapturingTransport:
    """An ``httpx.MockTransport`` that records every outbound request before answering."""

    handler: Callable[[httpx.Request], httpx.Response]
    requests: list[httpx.Request] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.transport = httpx.MockTransport(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        request.read()
        self.requests.append(request)
        return self.handler(request)

    def captured_text(self) -> list[str]:
        """URL, headers and body of every captured request, for marker searches."""
        return [
            f"{r.method} {r.url}\n{dict(r.headers)}\n{r.content.decode('utf-8', 'replace')}"
            for r in self.requests
        ]
