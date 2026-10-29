"""Fakes for candidate-service and the OCR engine."""

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.candidate import FileFetchError


class FakeCandidateService:
    def __init__(self, files: dict[str, bytes] | None = None) -> None:
        self.files = files or {}
        self.reports: list[tuple[str, int, str]] = []

    async def fetch_original_file(self, file_url: str) -> bytes:
        if file_url not in self.files:
            raise FileFetchError("the CV file could not be fetched")
        return self.files[file_url]

    async def report_status(
        self, *, callback_url: str, cv_version_id: str, attempt: int, parse_status: str
    ) -> None:
        self.reports.append((cv_version_id, attempt, parse_status))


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
