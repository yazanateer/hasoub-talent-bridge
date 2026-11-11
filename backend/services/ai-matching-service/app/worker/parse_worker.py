"""The parse worker: owns the parsing workflow inside ai-matching-service (5.3).

For each dequeued Parse_Job: fetch the Original_File through the presigned-style
URL, produce the Raw_Extraction (direct text, OCR_Fallback below the threshold),
obtain grounded Extracted_Fields through the Model_Client_Interface, persist the
artifacts, and report Parsed or Failed to candidate-service.

Idempotent per CV version (5.4, 8.4): artifacts are replaced, never duplicated; a
job already finished is only re-reported; a job superseded by a newer attempt is
skipped. A corrupt or unreadable file, or any processing error, reports Failed
(8.1). Nothing here writes canonical candidate data.

A job whose CV version was erased is dropped: nothing is written or reported. The
check is repeated under the job's row lock in the transaction that writes the
artifacts, so a concurrent erasure cannot be undone (candidate-file-and-admin-notes
13.5, design D1).
"""

import asyncio
import logging
import uuid
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.candidate import (
    CallbackRejectedError,
    CandidateServiceUnavailableError,
    StatusCallbackClient,
)
from app.models.parse_job import ParseJob, ParseJobStatus
from app.models.raw_extraction import RawExtraction
from app.models.structured_extraction import ExtractedField, StructuredExtraction
from app.services.erasure import is_erased
from app.services.model_client import ExtractedFieldDraft, ModelClient, ground
from app.services.text_extraction import OcrEngine, TextResult, extract_text

logger = logging.getLogger(__name__)

SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]

_REPORTED_STATUS = {ParseJobStatus.PARSED: "Parsed", ParseJobStatus.FAILED: "Failed"}


class ParseWorker:
    def __init__(
        self,
        *,
        sessions: SessionFactory,
        candidate: StatusCallbackClient,
        model: ModelClient,
        ocr: OcrEngine,
        ocr_threshold: int,
    ) -> None:
        self._sessions = sessions
        self._candidate = candidate
        self._model = model
        self._ocr = ocr
        self._ocr_threshold = ocr_threshold

    async def handle(self, job_id: uuid.UUID) -> None:
        async with self._sessions() as db:
            job = await db.get(ParseJob, job_id)
            if job is None:
                logger.warning("parse job %s not found", job_id)
                return
            if job.status in _REPORTED_STATUS:
                # Redelivered after finishing: report again; the callback is idempotent.
                await self._report(job)
                return
            if await self._superseded(db, job):
                logger.info("parse job %s superseded by a newer attempt", job_id)
                return
            if await is_erased(db, job.cv_version_id):
                logger.info("parse job %s dropped: its CV version was erased", job_id)
                return
            job.status = ParseJobStatus.PROCESSING
            cv_version_id = job.cv_version_id
            await db.commit()

            try:
                result, fields = await self._parse(job)
            except Exception:
                logger.exception("parse job %s failed", job_id)
                outcome = ParseJobStatus.FAILED
                parsed = None
            else:
                outcome = ParseJobStatus.PARSED
                parsed = (result, fields)
            # Re-check under the job's row lock, in the transaction that writes.
            locked = await db.scalar(
                select(ParseJob)
                .where(ParseJob.id == job_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            if locked is None or await is_erased(db, cv_version_id):
                await db.rollback()
                logger.info("parse job %s dropped: its CV version was erased", job_id)
                return
            if parsed is not None:
                await self._store(db, cv_version_id, *parsed)
            locked.status = outcome
            await db.commit()
            await self._report(locked)

    async def _superseded(self, db: AsyncSession, job: ParseJob) -> bool:
        newer = await db.scalar(
            select(ParseJob.id).where(
                ParseJob.cv_version_id == job.cv_version_id, ParseJob.attempt > job.attempt
            )
        )
        return newer is not None

    async def _parse(self, job: ParseJob) -> tuple[TextResult, list[ExtractedFieldDraft]]:
        data = await self._candidate.fetch_original_file(job.file_url)
        result = await asyncio.to_thread(
            extract_text, data, job.file_type, ocr_threshold=self._ocr_threshold, ocr=self._ocr
        )
        drafts = await self._model.extract(raw_text=result.text)
        return result, ground(result.text, drafts)

    async def _store(
        self,
        db: AsyncSession,
        cv_version_id: str,
        result: TextResult,
        fields: list[ExtractedFieldDraft],
    ) -> None:
        """Replace the version's artifacts: exactly one of each per version (5.4)."""
        raw = await db.scalar(
            select(RawExtraction).where(RawExtraction.cv_version_id == cv_version_id)
        )
        if raw is None:
            db.add(
                RawExtraction(
                    cv_version_id=cv_version_id, text=result.text, used_ocr=result.used_ocr
                )
            )
        else:
            raw.text = result.text
            raw.used_ocr = result.used_ocr
        await db.execute(
            delete(StructuredExtraction).where(StructuredExtraction.cv_version_id == cv_version_id)
        )
        await db.flush()
        db.add(
            StructuredExtraction(
                cv_version_id=cv_version_id,
                fields=[
                    ExtractedField(
                        position=position,
                        name=field.name,
                        value=field.value,
                        confidence=field.confidence,
                        provenance_start=field.start,
                        provenance_end=field.end,
                    )
                    for position, field in enumerate(fields)
                ],
            )
        )

    async def _report(self, job: ParseJob) -> None:
        try:
            await self._candidate.report_status(
                callback_url=job.callback_url,
                cv_version_id=job.cv_version_id,
                attempt=job.attempt,
                parse_status=_REPORTED_STATUS[job.status],
            )
        except (CandidateServiceUnavailableError, CallbackRejectedError):
            logger.exception("could not report parse job %s to candidate-service", job.id)
