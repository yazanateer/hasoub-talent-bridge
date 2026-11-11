"""Fakes for candidate-service, identity-service and the OCR engine."""

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.candidate import FileFetchError, TimelineEventOut
from app.clients.identity import (
    IdentityUnauthenticatedError,
    IdentityUnavailableError,
    UnrecognizedRoleError,
)
from app.services.session import Role, Session


class FakeCandidateService:
    def __init__(self, files: dict[str, bytes] | None = None) -> None:
        self.files = files or {}
        self.reports: list[tuple[str, int, str]] = []
        # matching-and-scoring C6 override events, as delivered.
        self.timeline_events: list[TimelineEventOut] = []

    async def fetch_original_file(self, file_url: str) -> bytes:
        if file_url not in self.files:
            raise FileFetchError("the CV file could not be fetched")
        return self.files[file_url]

    async def report_status(
        self, *, callback_url: str, cv_version_id: str, attempt: int, parse_status: str
    ) -> None:
        self.reports.append((cv_version_id, attempt, parse_status))

    async def post_timeline_event(self, event: TimelineEventOut) -> None:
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

    async def resolve_session(self, credentials: str) -> Session:
        self.calls.append(credentials)
        if not self.available:
            raise IdentityUnavailableError("identity-service request failed")
        if credentials in self.unknown_role_tokens:
            raise UnrecognizedRoleError("identity-service returned an unknown role")
        if credentials not in self.sessions:
            raise IdentityUnauthenticatedError("identity-service rejected the credentials")
        return self.sessions[credentials]
