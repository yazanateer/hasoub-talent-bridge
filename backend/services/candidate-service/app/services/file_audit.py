"""The File_View_Audit_Log (candidate-file-and-admin-notes, Requirements 9 and 10).

Recording happens in the service layer, after authorization and existence checks
and inside the transaction of the read, so a router cannot forget it and a
rejected request records nothing (9.4). If the entry cannot be written the caller
gets AuditUnavailable instead of the data (9.7). Entries are append-only; the one
sanctioned mutation, ``scrub_cv_references``, is called only by erasure (design D6).
"""

import base64
import binascii
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import exists, or_, select, tuple_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock, utcnow
from app.core.config import Settings
from app.models.candidate_record import CandidateRecord
from app.models.enums import ViewType
from app.models.erasure_tombstone import ErasureTombstone
from app.models.file_view_audit import FileViewAuditEntry
from app.services.errors import AuditUnavailable, Forbidden, NotFound, ValidationFailed
from app.services.session import Session


@dataclass(frozen=True)
class AuditPage:
    entries: Sequence[FileViewAuditEntry]
    next_cursor: str | None


def encode_cursor(viewed_at: datetime, seq: int) -> str:
    raw = f"{viewed_at.isoformat()}|{seq}".encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, int]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
        viewed_at, seq = raw.split("|")
        parsed = datetime.fromisoformat(viewed_at)
        if parsed.tzinfo is None:
            raise ValueError("naive timestamp")
        return parsed, int(seq)
    except (ValueError, binascii.Error, UnicodeDecodeError) as exc:
        raise ValidationFailed("The cursor is invalid.", field="cursor") from exc


class FileViewAuditService:
    def __init__(self, db: AsyncSession, settings: Settings, clock: Clock = utcnow) -> None:
        self._db = db
        self._settings = settings
        self._clock = clock

    async def _flush_or_fail(self) -> None:
        try:
            await self._db.flush()
        except Exception as exc:
            await self._db.rollback()
            raise AuditUnavailable() from exc

    async def record(
        self,
        *,
        admin_id: str,
        record_id: uuid.UUID,
        view_type: ViewType,
        cv_version_id: uuid.UUID | None = None,
    ) -> None:
        """Append one entry and flush; the caller commits through ``commit``."""
        self._db.add(
            FileViewAuditEntry(
                id=uuid.uuid4(),
                admin_identifier=admin_id,
                record_id=record_id,
                view_type=view_type,
                cv_version_id=cv_version_id,
                viewed_at=self._clock(),
            )
        )
        await self._flush_or_fail()

    async def record_many(
        self, *, admin_id: str, record_ids: Sequence[uuid.UUID], view_type: ViewType
    ) -> None:
        now = self._clock()
        self._db.add_all(
            FileViewAuditEntry(
                id=uuid.uuid4(),
                admin_identifier=admin_id,
                record_id=record_id,
                view_type=view_type,
                viewed_at=now,
            )
            for record_id in record_ids
        )
        await self._flush_or_fail()

    async def commit(self) -> None:
        """Commit the read's transaction; a failure withholds the data (9.7)."""
        try:
            await self._db.commit()
        except Exception as exc:
            await self._db.rollback()
            raise AuditUnavailable() from exc

    async def page(
        self, *, session: Session, record_id: uuid.UUID, limit: int | None, cursor: str | None
    ) -> AuditPage:
        """Newest first, at most 100 per page; reading is never itself audited (10.4).

        Works for an erased record: it exists while its row or tombstone does (14.7).
        """
        if not session.is_admin:
            raise Forbidden()
        known = await self._db.scalar(
            select(
                or_(
                    exists().where(CandidateRecord.id == record_id),
                    exists().where(ErasureTombstone.record_id == record_id),
                )
            )
        )
        if not known:
            raise NotFound()
        size = self._settings.audit_page_size(limit)
        query = select(FileViewAuditEntry).where(FileViewAuditEntry.record_id == record_id)
        if cursor is not None:
            viewed_at, seq = decode_cursor(cursor)
            query = query.where(
                tuple_(FileViewAuditEntry.viewed_at, FileViewAuditEntry.seq) < (viewed_at, seq)
            )
        rows = (
            await self._db.scalars(
                query.order_by(
                    FileViewAuditEntry.viewed_at.desc(), FileViewAuditEntry.seq.desc()
                ).limit(size + 1)
            )
        ).all()
        entries = rows[:size]
        next_cursor = (
            encode_cursor(entries[-1].viewed_at, entries[-1].seq) if len(rows) > size else None
        )
        return AuditPage(entries=entries, next_cursor=next_cursor)

    async def scrub_cv_references(self, *, record_id: uuid.UUID) -> None:
        """Null the CV version ids of a record's entries. Erasure only (14.4, design D6).

        A Core UPDATE: the ORM append-only guard stays in force everywhere else.
        """
        await self._db.execute(
            update(FileViewAuditEntry)
            .where(FileViewAuditEntry.record_id == record_id)
            .values(cv_version_id=None)
        )
