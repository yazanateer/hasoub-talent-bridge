"""Erasure of AI-derived artifacts at candidate-service's request.

candidate-file-and-admin-notes 13.5 (design D1). In one transaction, every
artifact held for the given CV versions is removed and each id is recorded in
``erased_cv_version`` so it can never be parsed again. Idempotent: repeating a
request yields the same state and the same answer (13.9).

``record_id`` is accepted for artifacts that will be keyed by candidate
(embeddings, match results; matching-and-scoring) and is unused until then.
``account_identifier``, when sent, erases the account's job-alert rows in the
same transaction (job-alerts 5.5).

Concurrency with the parse worker: both sides take the ``parse_job`` row locks
(the DELETE here, ``SELECT ... FOR UPDATE`` in the worker), so a parse still
running at erasure time either finishes before this transaction and its
artifacts are erased, or finds its job gone and writes nothing.
"""

from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import delete, exists, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.erased_cv_version import ErasedCvVersion
from app.models.job_alert import JobAlert, JobAlertItem, JobAlertSetting
from app.models.parse_job import ParseJob
from app.models.raw_extraction import RawExtraction
from app.models.structured_extraction import ExtractedField, StructuredExtraction


async def is_erased(db: AsyncSession, cv_version_id: str) -> bool:
    found = await db.scalar(select(exists().where(ErasedCvVersion.cv_version_id == cv_version_id)))
    return bool(found)


class ArtifactErasureService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def erase(
        self, *, cv_version_ids: Sequence[str], account_identifier: str | None = None
    ) -> list[str]:
        """Erase every artifact of the versions, record their tombstones, and, when
        the account is named, its job-alert rows, all in one transaction.

        ``account_identifier`` arrives with candidate-service's request (job-alerts
        1.2). Its setting, items and alerts go with the artifacts (5.5); a request
        without it erases what it always did.
        """
        ids = sorted(set(cv_version_ids))
        if ids or account_identifier is not None:
            try:
                if ids:
                    await self._erase_versions(ids)
                if account_identifier is not None:
                    await self._erase_job_alerts(account_identifier)
                await self._db.commit()
            except Exception:
                await self._db.rollback()
                raise
        return list(cv_version_ids)

    async def _erase_versions(self, ids: Sequence[str]) -> None:
        extractions = select(StructuredExtraction.id).where(
            StructuredExtraction.cv_version_id.in_(ids)
        )
        await self._db.execute(
            delete(ExtractedField).where(ExtractedField.extraction_id.in_(extractions))
        )
        await self._db.execute(
            delete(StructuredExtraction).where(StructuredExtraction.cv_version_id.in_(ids))
        )
        await self._db.execute(delete(RawExtraction).where(RawExtraction.cv_version_id.in_(ids)))
        # The parse job holds the presigned file URL, so it goes too.
        await self._db.execute(delete(ParseJob).where(ParseJob.cv_version_id.in_(ids)))
        now = datetime.now(UTC)
        await self._db.execute(
            insert(ErasedCvVersion)
            .values([{"cv_version_id": vid, "erased_at": now} for vid in ids])
            .on_conflict_do_nothing(index_elements=["cv_version_id"])
        )

    async def _erase_job_alerts(self, account_identifier: str) -> None:
        """The account's alert setting, items and alerts (job-alerts 5.5).

        Items first: they may reference an alert.
        """
        for model in (JobAlertItem, JobAlert, JobAlertSetting):
            await self._db.execute(
                delete(model).where(model.account_identifier == account_identifier)
            )
