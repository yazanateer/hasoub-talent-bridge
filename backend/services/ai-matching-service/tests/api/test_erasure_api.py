"""The erasure contract and the erased-version guard (candidate-file-and-admin-notes D1)."""

import uuid
from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_queue
from app.db.session import get_session
from app.main import create_app
from app.models.erased_cv_version import ErasedCvVersion
from app.models.parse_job import ParseJob, ParseJobStatus
from app.models.raw_extraction import RawExtraction
from app.models.structured_extraction import ExtractedField, StructuredExtraction
from app.services.erasure import ArtifactErasureService
from app.services.model_client import ExtractedFieldDraft, StubModelClient
from app.services.queue import LocalQueue
from app.services.text_extraction import PDF_TYPE
from app.worker.parse_worker import ParseWorker
from tests.conftest import requires_db
from tests.fakes import FakeCandidateService, FakeOcr, sessions_for
from tests.fixtures.documents import pdf_with_text

pytestmark = [pytest.mark.integration, requires_db]

PDF = pdf_with_text(["Dana Levi", "dana.levi@example.com", "Skills: Python, SQL"])
URL = "/cv-files/a?expires=1&signature=s"


async def _job(db: AsyncSession, version: str) -> ParseJob:
    job = ParseJob(
        cv_version_id=version,
        attempt=1,
        status=ParseJobStatus.QUEUED,
        file_url=URL,
        file_type=PDF_TYPE,
        callback_url=f"/internal/cv-versions/{version}/parse-status?token=t",
    )
    db.add(job)
    await db.commit()
    return job


def _worker(db: AsyncSession, candidate: FakeCandidateService, model: object = None) -> ParseWorker:
    return ParseWorker(
        sessions=sessions_for(db),
        candidate=candidate,
        model=model or StubModelClient(),  # type: ignore[arg-type]
        ocr=FakeOcr(),
        ocr_threshold=20,
    )


async def _artifact_counts(db: AsyncSession, version: str) -> dict[str, int]:
    fields = (
        select(func.count())
        .select_from(ExtractedField)
        .join(StructuredExtraction, StructuredExtraction.id == ExtractedField.extraction_id)
        .where(StructuredExtraction.cv_version_id == version)
    )
    counts = {"extracted_field": int(await db.scalar(fields) or 0)}
    for name, model in (
        ("structured_extraction", StructuredExtraction),
        ("raw_extraction", RawExtraction),
        ("parse_job", ParseJob),
    ):
        query = select(func.count()).select_from(model).where(model.cv_version_id == version)
        counts[name] = int(await db.scalar(query) or 0)
    return counts


@pytest.fixture
async def client(db_session: AsyncSession) -> AsyncIterator[AsyncClient]:
    app = create_app()
    queue = LocalQueue()
    app.dependency_overrides[get_session] = lambda: db_session
    app.dependency_overrides[get_queue] = lambda: queue
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    await queue.stop()


async def test_erasure_removes_all_artifacts_idempotently(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    version, other = str(uuid.uuid4()), str(uuid.uuid4())
    candidate = FakeCandidateService({URL: PDF})
    for v in (version, other):
        await _worker(db_session, candidate).handle((await _job(db_session, v)).id)
    assert all(n > 0 for n in (await _artifact_counts(db_session, version)).values())

    body = {"erasure_id": "e-1", "record_id": "r-1", "cv_version_ids": [version]}
    first = await client.post("/erasure-requests", json=body)
    repeat = await client.post("/erasure-requests", json=body)
    assert first.status_code == repeat.status_code == 200
    assert (
        first.json() == repeat.json() == {"erasure_id": "e-1", "erased_cv_version_ids": [version]}
    )
    assert set((await _artifact_counts(db_session, version)).values()) == {0}
    assert all(n > 0 for n in (await _artifact_counts(db_session, other)).values())
    assert await db_session.get(ErasedCvVersion, version) is not None


async def test_an_erased_version_cannot_be_parsed_again(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    version = str(uuid.uuid4())
    await ArtifactErasureService(db_session).erase(cv_version_ids=[version])
    response = await client.post(
        "/parse-jobs",
        json={
            "cv_version_id": version,
            "attempt": 2,
            "file_url": URL,
            "file_type": PDF_TYPE,
            "callback_url": "/internal/x?token=t",
        },
    )
    assert response.status_code == 409


async def test_worker_drops_a_job_whose_version_was_erased_mid_parse(
    db_session: AsyncSession,
) -> None:
    version = str(uuid.uuid4())
    job = await _job(db_session, version)
    job_id = job.id

    class ErasingModel(StubModelClient):
        async def extract(self, *, raw_text: str) -> list[ExtractedFieldDraft]:
            # candidate-service erases the version while the parse is running.
            await ArtifactErasureService(db_session).erase(cv_version_ids=[version])
            return await super().extract(raw_text=raw_text)

    candidate = FakeCandidateService({URL: PDF})
    await _worker(db_session, candidate, ErasingModel()).handle(job_id)
    assert set((await _artifact_counts(db_session, version)).values()) == {0}
    assert candidate.reports == []


async def test_worker_skips_a_queued_job_for_an_erased_version(db_session: AsyncSession) -> None:
    version = str(uuid.uuid4())
    job = await _job(db_session, version)
    job_id = job.id
    db_session.add(ErasedCvVersion(cv_version_id=version, erased_at=job.created_at))
    await db_session.commit()
    candidate = FakeCandidateService({URL: PDF})
    await _worker(db_session, candidate).handle(job_id)
    counts = await _artifact_counts(db_session, version)
    assert counts["raw_extraction"] == counts["structured_extraction"] == 0
    assert candidate.reports == []


async def test_the_optional_account_identifier_is_accepted(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """job-alerts 1.2: the field is additive; the answer is the same with or without it."""
    version = str(uuid.uuid4())
    base = {"erasure_id": "e-acc", "record_id": "r-acc", "cv_version_ids": [version]}
    without = await client.post("/erasure-requests", json=base)
    with_account = await client.post(
        "/erasure-requests", json={**base, "account_identifier": "acc-1"}
    )
    assert without.status_code == with_account.status_code == 200
    assert without.json() == with_account.json()
    assert await db_session.get(ErasedCvVersion, version) is not None


@pytest.mark.parametrize("account", ["", "a" * 65, 7])
async def test_a_malformed_account_identifier_is_refused(
    client: AsyncClient, account: object
) -> None:
    body = {
        "erasure_id": "e-bad",
        "record_id": "r",
        "cv_version_ids": [],
        "account_identifier": account,
    }
    response = await client.post("/erasure-requests", json=body)
    assert response.status_code == 422


def test_the_candidate_service_body_matches_the_published_schema() -> None:
    """Contract: the exact bodies candidate-service sends, with and without the field."""
    from app.schemas.erasure import ErasureRequestIn

    old = {"erasure_id": "e-1", "record_id": "r-1", "cv_version_ids": ["v1", "v2"]}
    new = {**old, "account_identifier": "acc-2"}
    assert ErasureRequestIn.model_validate(old).account_identifier is None
    assert ErasureRequestIn.model_validate(new).account_identifier == "acc-2"


# --- job-alerts 2.5: erasure deletes the account's alert data (5.5) ------------------


async def _alert_rows(db: AsyncSession, account: str) -> dict[str, int]:
    from app.models import JobAlert, JobAlertItem, JobAlertSetting

    counts: dict[str, int] = {}
    for name, model in (
        ("setting", JobAlertSetting),
        ("item", JobAlertItem),
        ("alert", JobAlert),
    ):
        query = select(func.count()).select_from(model).where(model.account_identifier == account)
        counts[name] = int(await db.scalar(query) or 0)
    return counts


async def _alert_data(db: AsyncSession, account: str) -> None:
    """A setting, an alert with a sent item, and a pending item, for one account."""
    from datetime import UTC, datetime

    from app.models import JobAlert, JobAlertItem, JobAlertSetting

    now = datetime(2026, 11, 28, 7, tzinfo=UTC)
    alert = JobAlert(
        id=uuid.uuid4(),
        account_identifier=account,
        business_date=now.date(),
        state="sent",
        job_ids=["job-1"],
        created_at=now,
        sent_at=now,
    )
    db.add_all(
        [
            JobAlertSetting(
                account_identifier=account,
                record_id=f"rec-{account}",
                enabled=True,
                changed_at=now,
                created_at=now,
            ),
            alert,
        ]
    )
    await db.flush()
    db.add_all(
        [
            JobAlertItem(
                account_identifier=account,
                job_id="job-1",
                state="sent",
                discovered_at=now,
                job_alert_id=alert.id,
            ),
            JobAlertItem(
                account_identifier=account, job_id="job-2", state="pending", discovered_at=now
            ),
        ]
    )
    await db.commit()


async def test_erasure_with_the_account_removes_its_alert_data_only(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    version = str(uuid.uuid4())
    candidate = FakeCandidateService({URL: PDF})
    await _worker(db_session, candidate).handle((await _job(db_session, version)).id)
    await _alert_data(db_session, "acc-gone")
    await _alert_data(db_session, "acc-stays")
    body = {
        "erasure_id": "e-ja",
        "record_id": "r-ja",
        "cv_version_ids": [version],
        "account_identifier": "acc-gone",
    }

    first = await client.post("/erasure-requests", json=body)
    repeat = await client.post("/erasure-requests", json=body)

    assert first.status_code == repeat.status_code == 200
    assert first.json() == repeat.json()
    assert await _alert_rows(db_session, "acc-gone") == {"setting": 0, "item": 0, "alert": 0}
    assert await _alert_rows(db_session, "acc-stays") == {"setting": 1, "item": 2, "alert": 1}
    assert set((await _artifact_counts(db_session, version)).values()) == {0}


async def test_erasure_without_the_account_leaves_alert_data_alone(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await _alert_data(db_session, "acc-1")
    body = {"erasure_id": "e-old", "record_id": "r-old", "cv_version_ids": [str(uuid.uuid4())]}
    assert (await client.post("/erasure-requests", json=body)).status_code == 200
    assert await _alert_rows(db_session, "acc-1") == {"setting": 1, "item": 2, "alert": 1}


async def test_an_account_with_no_cv_versions_is_still_erased(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await _alert_data(db_session, "acc-1")
    body = {
        "erasure_id": "e-0",
        "record_id": "r-0",
        "cv_version_ids": [],
        "account_identifier": "acc-1",
    }
    response = await client.post("/erasure-requests", json=body)
    assert response.status_code == 200
    assert response.json() == {"erasure_id": "e-0", "erased_cv_version_ids": []}
    assert await _alert_rows(db_session, "acc-1") == {"setting": 0, "item": 0, "alert": 0}


async def test_artifacts_and_alert_data_go_in_one_transaction(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If the alert rows cannot be erased, the artifacts are not erased either."""
    version = str(uuid.uuid4())
    candidate = FakeCandidateService({URL: PDF})
    await _worker(db_session, candidate).handle((await _job(db_session, version)).id)
    await _alert_data(db_session, "acc-1")
    before = await _artifact_counts(db_session, version)

    async def failing(self: ArtifactErasureService, account_identifier: str) -> None:
        raise RuntimeError("alert erasure failed")

    monkeypatch.setattr(ArtifactErasureService, "_erase_job_alerts", failing)
    with pytest.raises(RuntimeError):
        await ArtifactErasureService(db_session).erase(
            cv_version_ids=[version], account_identifier="acc-1"
        )

    assert await _artifact_counts(db_session, version) == before
    assert await db_session.get(ErasedCvVersion, version) is None
    assert await _alert_rows(db_session, "acc-1") == {"setting": 1, "item": 2, "alert": 1}


async def test_nothing_is_left_for_a_later_run_and_the_stop_link_is_dead(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """After erasure no pending item or setting remains for a run to pick up (5.5).

    The Alert_Run itself is built in task group 3; its own test covers the email.
    """
    from datetime import UTC, datetime

    from app.services.job_alert_settings import JobAlertSettingService, StopOutcome
    from app.services.job_alert_token import sign_stop_token

    await _alert_data(db_session, "acc-1")
    now = datetime(2026, 11, 28, 7, tzinfo=UTC)
    link = sign_stop_token("acc-1", secret="s3cret", now=now, ttl_days=90)
    body = {
        "erasure_id": "e-1",
        "record_id": "r-1",
        "cv_version_ids": [],
        "account_identifier": "acc-1",
    }
    assert (await client.post("/erasure-requests", json=body)).status_code == 200

    assert await _alert_rows(db_session, "acc-1") == {"setting": 0, "item": 0, "alert": 0}
    service = JobAlertSettingService(db_session, link_secret="s3cret", clock=lambda: now)
    assert await service.stop(link) is StopOutcome.INVALID
    assert await _alert_rows(db_session, "acc-1") == {"setting": 0, "item": 0, "alert": 0}
