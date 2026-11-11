"""Erasure of AI-derived artifacts at candidate-service's request.

candidate-file-and-admin-notes 13.5 (design D1). In one transaction, every
artifact held for the given CV versions is removed and each id is recorded in
``erased_cv_version`` so it can never be parsed again. Idempotent: repeating a
request yields the same state and the same answer (13.9).

``record_id`` is accepted for artifacts that will be keyed by candidate
(embeddings, match results; matching-and-scoring) and is unused until then.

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
from app.models.parse_job import ParseJob
from app.models.raw_extraction import RawExtraction
from app.models.structured_extraction import ExtractedField, StructuredExtraction


async def is_erased(db: AsyncSession, cv_version_id: str) -> bool:
    found = await db.scalar(select(exists().where(ErasedCvVersion.cv_version_id == cv_version_id)))
    return bool(found)


class ArtifactErasureService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def erase(self, *, cv_version_ids: Sequence[str]) -> list[str]:
        """Erase every artifact of the versions and record their tombstones."""
        ids = sorted(set(cv_version_ids))
        if ids:
            extractions = select(StructuredExtraction.id).where(
                StructuredExtraction.cv_version_id.in_(ids)
            )
            try:
                await self._db.execute(
                    delete(ExtractedField).where(ExtractedField.extraction_id.in_(extractions))
                )
                await self._db.execute(
                    delete(StructuredExtraction).where(StructuredExtraction.cv_version_id.in_(ids))
                )
                await self._db.execute(
                    delete(RawExtraction).where(RawExtraction.cv_version_id.in_(ids))
                )
                # The parse job holds the presigned file URL, so it goes too.
                await self._db.execute(delete(ParseJob).where(ParseJob.cv_version_id.in_(ids)))
                now = datetime.now(UTC)
                await self._db.execute(
                    insert(ErasedCvVersion)
                    .values([{"cv_version_id": vid, "erased_at": now} for vid in ids])
                    .on_conflict_do_nothing(index_elements=["cv_version_id"])
                )
                await self._db.commit()
            except Exception:
                await self._db.rollback()
                raise
        return list(cv_version_ids)
