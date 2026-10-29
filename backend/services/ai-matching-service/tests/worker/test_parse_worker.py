import uuid

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.parse_job import ParseJob, ParseJobStatus
from app.models.raw_extraction import RawExtraction
from app.models.structured_extraction import ExtractedField, StructuredExtraction
from app.services.model_client import StubModelClient
from app.services.text_extraction import DOCX_TYPE, PDF_TYPE
from app.worker.parse_worker import ParseWorker
from tests.conftest import requires_db
from tests.fakes import FakeCandidateService, FakeOcr, sessions_for
from tests.fixtures.documents import docx_with_paragraphs, pdf_with_text

pytestmark = [pytest.mark.integration, requires_db]

PDF = pdf_with_text(["Dana Levi", "dana.levi@example.com", "Skills: Python, SQL, Docker"])


async def _job(
    db: AsyncSession, version: str, url: str, attempt: int = 1, file_type: str = PDF_TYPE
) -> ParseJob:
    job = ParseJob(
        cv_version_id=version,
        attempt=attempt,
        status=ParseJobStatus.QUEUED,
        file_url=url,
        file_type=file_type,
        callback_url=f"/internal/cv-versions/{version}/parse-status?token=t",
    )
    db.add(job)
    await db.commit()
    return job


def _worker(db: AsyncSession, candidate: FakeCandidateService, ocr_text: str = "") -> ParseWorker:
    return ParseWorker(
        sessions=sessions_for(db),
        candidate=candidate,
        model=StubModelClient(),
        ocr=FakeOcr(ocr_text),
        ocr_threshold=20,
    )


async def _counts(db: AsyncSession, version: str) -> tuple[int, int]:
    raw = await db.scalar(
        select(func.count())
        .select_from(RawExtraction)
        .where(RawExtraction.cv_version_id == version)
    )
    structured = await db.scalar(
        select(func.count())
        .select_from(StructuredExtraction)
        .where(StructuredExtraction.cv_version_id == version)
    )
    return int(raw or 0), int(structured or 0)


async def test_pdf_job_produces_grounded_artifacts_and_reports_parsed(
    db_session: AsyncSession,
) -> None:
    version = str(uuid.uuid4())
    candidate = FakeCandidateService({"/f/1": PDF})
    job = await _job(db_session, version, "/f/1")

    await _worker(db_session, candidate).handle(job.id)

    assert candidate.reports == [(version, 1, "Parsed")]
    assert job.status is ParseJobStatus.PARSED
    raw = await db_session.scalar(
        select(RawExtraction).where(RawExtraction.cv_version_id == version)
    )
    assert raw is not None and not raw.used_ocr and "dana.levi@example.com" in raw.text
    extraction = await db_session.scalar(
        select(StructuredExtraction).where(StructuredExtraction.cv_version_id == version)
    )
    assert extraction is not None
    values = {f.name: f.value for f in extraction.fields}
    assert values["email"] == "dana.levi@example.com"
    for field in extraction.fields:
        assert raw.text[field.provenance_start : field.provenance_end] == field.value


async def test_reprocessing_and_retries_never_duplicate_artifacts(db_session: AsyncSession) -> None:
    version = str(uuid.uuid4())
    candidate = FakeCandidateService({"/f/1": PDF, "/f/2": PDF})
    first = await _job(db_session, version, "/f/1")
    worker = _worker(db_session, candidate)

    await worker.handle(first.id)
    await worker.handle(first.id)  # redelivered: re-reported only
    retry = await _job(db_session, version, "/f/2", attempt=2)
    await worker.handle(retry.id)

    assert await _counts(db_session, version) == (1, 1)
    fields = await db_session.scalar(
        select(func.count())
        .select_from(ExtractedField)
        .join(StructuredExtraction)
        .where(StructuredExtraction.cv_version_id == version)
    )
    raw = await db_session.scalar(
        select(RawExtraction).where(RawExtraction.cv_version_id == version)
    )
    assert raw is not None
    expected = await StubModelClient().extract(raw_text=raw.text)
    assert fields == len(expected)  # one set of fields, not one per run
    assert candidate.reports == [
        (version, 1, "Parsed"),
        (version, 1, "Parsed"),
        (version, 2, "Parsed"),
    ]


async def test_superseded_attempt_is_skipped(db_session: AsyncSession) -> None:
    version = str(uuid.uuid4())
    candidate = FakeCandidateService({"/f/1": PDF})
    old = await _job(db_session, version, "/f/1")
    await _job(db_session, version, "/f/1", attempt=2)

    await _worker(db_session, candidate).handle(old.id)

    assert candidate.reports == []
    assert await _counts(db_session, version) == (0, 0)


@pytest.mark.parametrize(
    ("files", "url"),
    [({"/f/1": b"%PDF-1.7 corrupt"}, "/f/1"), ({}, "/f/expired")],
)
async def test_corrupt_or_unfetchable_file_reports_failed(
    db_session: AsyncSession, files: dict[str, bytes], url: str
) -> None:
    version = str(uuid.uuid4())
    candidate = FakeCandidateService(files)
    job = await _job(db_session, version, url)

    await _worker(db_session, candidate).handle(job.id)

    assert candidate.reports == [(version, 1, "Failed")]
    assert job.status is ParseJobStatus.FAILED
    assert await _counts(db_session, version) == (0, 0)


async def test_scanned_pdf_uses_ocr_and_hebrew_docx_is_preserved(db_session: AsyncSession) -> None:
    scanned, hebrew = str(uuid.uuid4()), str(uuid.uuid4())
    docx_bytes = docx_with_paragraphs(["דנה לוי", "dana@example.com", "מפתחת Python ו-SQL"])
    candidate = FakeCandidateService({"/f/scan": pdf_with_text([]), "/f/he": docx_bytes})
    worker = _worker(db_session, candidate, ocr_text="Dana Levi\ndana@example.com\nPython")
    scan_job = await _job(db_session, scanned, "/f/scan")
    he_job = await _job(db_session, hebrew, "/f/he", file_type=DOCX_TYPE)

    await worker.handle(scan_job.id)
    await worker.handle(he_job.id)

    scan_raw = await db_session.scalar(
        select(RawExtraction).where(RawExtraction.cv_version_id == scanned)
    )
    he_raw = await db_session.scalar(
        select(RawExtraction).where(RawExtraction.cv_version_id == hebrew)
    )
    assert scan_raw is not None and scan_raw.used_ocr
    assert he_raw is not None and "דנה לוי" in he_raw.text and not he_raw.used_ocr
