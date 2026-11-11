"""Parse_Job intake and extraction reads (cv-upload-and-parsing 5.2, 5.4).

A parse request creates, or finds, the Parse_Job keyed by (cv_version_id, attempt)
and hands it to the Background_Queue_Interface. A repeated request for the same
attempt returns the existing job without enqueuing it again. Nothing here writes
canonical candidate data: Confirmed_CV_Facts live only in candidate-service.
"""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.parse_job import ParseJob, ParseJobStatus
from app.models.raw_extraction import RawExtraction
from app.models.structured_extraction import StructuredExtraction
from app.services.erasure import is_erased
from app.services.queue import JobQueue


class ExtractionNotFound(Exception):
    """No Structured_Extraction exists (yet) for the CV version."""


class CvVersionErased(Exception):
    """The CV version's artifacts were erased; it may not be parsed again."""


class ParseJobService:
    def __init__(self, db: AsyncSession, queue: JobQueue) -> None:
        self._db = db
        self._queue = queue

    async def _find(self, cv_version_id: str, attempt: int) -> ParseJob | None:
        return await self._db.scalar(
            select(ParseJob).where(
                ParseJob.cv_version_id == cv_version_id, ParseJob.attempt == attempt
            )
        )

    async def submit(
        self,
        *,
        cv_version_id: str,
        attempt: int,
        file_url: str,
        file_type: str,
        callback_url: str,
    ) -> ParseJob:
        """Record the job once per (cv_version_id, attempt) and enqueue it (5.2, 5.4).

        Refused for an erased version (candidate-file-and-admin-notes, design D1).
        """
        if await is_erased(self._db, cv_version_id):
            raise CvVersionErased(cv_version_id)
        existing = await self._find(cv_version_id, attempt)
        if existing is not None:
            return existing
        job = ParseJob(
            cv_version_id=cv_version_id,
            attempt=attempt,
            status=ParseJobStatus.QUEUED,
            file_url=file_url,
            file_type=file_type,
            callback_url=callback_url,
        )
        self._db.add(job)
        try:
            await self._db.commit()
        except IntegrityError:
            # A concurrent request for the same attempt won the insert.
            await self._db.rollback()
            winner = await self._find(cv_version_id, attempt)
            assert winner is not None
            return winner
        await self._queue.enqueue(job.id)
        return job

    async def get_extraction(self, cv_version_id: str) -> tuple[StructuredExtraction, str]:
        """The version's Structured_Extraction and the Raw_Extraction text it cites."""
        row = (
            await self._db.execute(
                select(StructuredExtraction, RawExtraction.text)
                .join(
                    RawExtraction, RawExtraction.cv_version_id == StructuredExtraction.cv_version_id
                )
                .where(StructuredExtraction.cv_version_id == cv_version_id)
            )
        ).first()
        if row is None:
            raise ExtractionNotFound(cv_version_id)
        extraction, raw_text = row
        return extraction, raw_text
