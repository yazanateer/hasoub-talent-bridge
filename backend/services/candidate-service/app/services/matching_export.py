"""Internal matching contract served to ai-matching-service (matching-and-scoring).

candidate-service stays the source of truth for the candidate profile and the
Confirmed_CV_Facts; this module exports exactly the slice ai-matching-service may
hold in its Candidate_Snapshot (contract C1), the AI-usable notes (C2, empty until
candidate-file-and-admin-notes adds the table) and accepts the override timeline
event (C6). Nothing here is reachable by a Candidate or an HL_Admin directly: the
router that exposes it sits behind the internal service key.

Privacy rules enforced here, not in the router (NFR 1.3, PRD A1):

* contact fields (``contact_email``, ``phone_number``) never leave this module;
* only current records are exported; ``facts_version_id`` and ``facts`` stay null
  until the candidate has explicitly Confirmed a CV version, so a parsed-but-
  unconfirmed CV can never reach search or scoring (5.9);
* the notes query carries ``tier = 'ai_usable'`` at the database; there is no
  parameter to request another tier (6.1).
"""

import base64
import binascii
import hashlib
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Exists, Select, exists, select
from sqlalchemy import text as sql_text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock, utcnow
from app.models.candidate_record import CandidateRecord
from app.models.candidate_timeline import CandidateTimelineEntry
from app.models.confirmed_cv_facts import ConfirmedCvFacts
from app.models.cv_document import CvDocument
from app.models.cv_version import CvVersion
from app.models.enums import LifecycleState, TimelineEventType
from app.services.cv import current_confirmed_facts
from app.services.errors import NotFound, ValidationFailed
from app.services.timeline import TimelineService

# Upper bound on one C1 page; the router clamps ``limit`` to it.
MAX_PAGE_SIZE = 200

# C2 query, written against the candidate-file-and-admin-notes (spec 6) table from
# day one. The predicate is part of the statement, not a parameter: a caller can
# only ever receive AI-usable notes (6.1). Spec 6 flips ``NOTES_TABLE_EXISTS`` when
# its migration creates ``candidate_admin_note``; until then the statement is never
# executed and the contract answers "no notes".
AI_USABLE_NOTES_QUERY = sql_text(
    "SELECT id AS note_id, body AS text, updated_at "
    "FROM candidate_admin_note "
    "WHERE record_id = :record_id AND tier = 'ai_usable' "
    "ORDER BY updated_at, id"
)
NOTES_TABLE_EXISTS = False
# Fingerprint reported when a record has no AI-usable notes (design C2).
NO_NOTES_FINGERPRINT = "none"


@dataclass(frozen=True)
class EligibleProfileFields:
    """The registration-profile slice exported on C1; no contact data."""

    full_name: str
    location: str
    years_experience: int
    desired_title: str | None
    key_skills: list[str]
    preferred_languages: list[str]
    summary: str | None


@dataclass(frozen=True)
class EligibleProfile:
    """One C1 item: a current candidate record and its current Confirmed_CV_Facts.

    ``facts_version_id`` and ``facts`` are None until a version is Confirmed; the
    snapshot then stays ``eligible = false`` on the matching side (5.9).
    """

    record_id: uuid.UUID
    account_identifier: str
    lifecycle_state: LifecycleState
    facts_version_id: uuid.UUID | None
    profile: EligibleProfileFields
    facts: Mapping[str, Any] | None
    # Later of the profile change and the facts confirmation, so a ``since`` pull
    # after a confirmation still sees the record.
    updated_at: datetime


@dataclass(frozen=True)
class EligibleProfilePage:
    items: Sequence[EligibleProfile]
    next_cursor: str | None


@dataclass(frozen=True)
class AiUsableNote:
    note_id: uuid.UUID
    text: str
    updated_at: datetime


@dataclass(frozen=True)
class AiUsableNotes:
    record_id: uuid.UUID
    notes: Sequence[AiUsableNote] = field(default_factory=tuple)
    fingerprint: str = NO_NOTES_FINGERPRINT


@dataclass(frozen=True)
class OverrideEvent:
    """C6 payload after validation: the only event type this contract accepts."""

    record_id: uuid.UUID
    actor_id: str
    idempotency_key: str
    detail: Mapping[str, Any]


def build_profile(record: CandidateRecord, facts: ConfirmedCvFacts | None) -> EligibleProfile:
    """The C1 item for a record; the single place that picks which columns leave.

    Contact fields are deliberately absent (NFR 1.3). ``facts`` is the Confirmed
    version's JSON as the candidate confirmed it (cv-upload-and-parsing 7.8).
    """
    updated_at = record.updated_at
    if facts is not None and facts.confirmed_at > updated_at:
        updated_at = facts.confirmed_at
    return EligibleProfile(
        record_id=record.id,
        account_identifier=record.account_identifier,
        lifecycle_state=record.lifecycle_state,
        facts_version_id=facts.version_id if facts is not None else None,
        profile=EligibleProfileFields(
            full_name=record.full_name,
            location=record.location,
            years_experience=record.years_experience,
            desired_title=record.desired_title,
            key_skills=list(record.key_skills or []),
            preferred_languages=list(record.preferred_languages or []),
            summary=record.summary,
        ),
        facts=dict(facts.facts) if facts is not None else None,
        updated_at=updated_at,
    )


def notes_fingerprint(notes: Sequence[AiUsableNote]) -> str:
    """``sha256`` over the sorted ``(note_id, updated_at)`` pairs; ``"none"`` when empty.

    ai-matching-service stores it on the snapshot and marks results stale when it
    changes (6.4), so it must depend only on which notes exist and when they changed.
    """
    if not notes:
        return NO_NOTES_FINGERPRINT
    pairs = sorted((str(n.note_id), n.updated_at.astimezone(UTC).isoformat()) for n in notes)
    digest = hashlib.sha256()
    for note_id, updated_at in pairs:
        digest.update(f"{note_id}|{updated_at}\n".encode())
    return digest.hexdigest()


def encode_cursor(updated_at: datetime, record_id: uuid.UUID) -> str:
    """Opaque keyset cursor over ``(candidate_record.updated_at, id)``."""
    raw = f"{updated_at.astimezone(UTC).isoformat()}|{record_id}".encode()
    return base64.urlsafe_b64encode(raw).decode("ascii")


def decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode()
        stamp, record_id = raw.split("|", 1)
        return datetime.fromisoformat(stamp), uuid.UUID(record_id)
    except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
        raise ValidationFailed("The cursor is not valid.", field="cursor") from exc


def _confirmed_since(since: datetime) -> Exists:
    """EXISTS: some version of the record was Confirmed at or after ``since``."""
    return exists(
        select(ConfirmedCvFacts.id)
        .join(CvVersion, CvVersion.id == ConfirmedCvFacts.version_id)
        .join(CvDocument, CvDocument.id == CvVersion.document_id)
        .where(CvDocument.record_id == CandidateRecord.id)
        .where(ConfirmedCvFacts.confirmed_at >= since)
    )


def eligible_records_query(
    *, since: datetime | None, cursor: str | None, limit: int
) -> Select[CandidateRecord]:
    """Current records ordered by ``(updated_at, id)``, one row past ``limit``.

    ``since`` keeps a record whose profile changed or whose CV was Confirmed at or
    after that instant. ``cursor`` resumes strictly after the row it names.
    """
    query = (
        select(CandidateRecord)
        .where(CandidateRecord.is_current.is_(True))
        .order_by(CandidateRecord.updated_at, CandidateRecord.id)
        .limit(limit + 1)
    )
    if since is not None:
        query = query.where((CandidateRecord.updated_at >= since) | _confirmed_since(since))
    if cursor is not None:
        after_at, after_id = decode_cursor(cursor)
        query = query.where(
            (CandidateRecord.updated_at > after_at)
            | ((CandidateRecord.updated_at == after_at) & (CandidateRecord.id > after_id))
        )
    return query


class MatchingExportService:
    def __init__(self, db: AsyncSession, clock: Clock = utcnow) -> None:
        self._db = db
        self._clock = clock
        self._timeline = TimelineService(db)

    # --- C1: eligible profiles --------------------------------------------------

    async def _current_facts_for(
        self, record_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, ConfirmedCvFacts | None]:
        """Each record's current Confirmed_CV_Facts (cv-upload-and-parsing 9.4, 9.5)."""
        if not record_ids:
            return {}
        documents = (
            await self._db.scalars(select(CvDocument).where(CvDocument.record_id.in_(record_ids)))
        ).all()
        versions = (
            await self._db.scalars(
                select(CvVersion).where(CvVersion.document_id.in_([d.id for d in documents]))
            )
        ).all()
        facts_rows = (
            await self._db.scalars(
                select(ConfirmedCvFacts).where(
                    ConfirmedCvFacts.version_id.in_([v.id for v in versions])
                )
            )
        ).all()
        facts = {row.version_id: row for row in facts_rows}
        by_document: dict[uuid.UUID, list[CvVersion]] = {}
        for version in versions:
            by_document.setdefault(version.document_id, []).append(version)
        current: dict[uuid.UUID, ConfirmedCvFacts | None] = dict.fromkeys(record_ids)
        for document in documents:
            current[document.record_id] = current_confirmed_facts(
                by_document.get(document.id, []), facts, document.current_version_id
            )
        return current

    async def list_eligible(
        self, *, since: datetime | None, cursor: str | None, limit: int
    ) -> EligibleProfilePage:
        """One C1 page of current records; ``next_cursor`` is None on the last page."""
        limit = max(1, min(limit, MAX_PAGE_SIZE))
        rows = (
            await self._db.scalars(eligible_records_query(since=since, cursor=cursor, limit=limit))
        ).all()
        has_more = len(rows) > limit
        records = rows[:limit]
        facts = await self._current_facts_for([r.id for r in records])
        items = [build_profile(record, facts[record.id]) for record in records]
        next_cursor = None
        if has_more:
            last = records[-1]
            next_cursor = encode_cursor(last.updated_at, last.id)
        return EligibleProfilePage(items=items, next_cursor=next_cursor)

    async def get_eligible(self, *, record_id: uuid.UUID) -> EligibleProfile | None:
        """The C1 item for one record; None when it does not exist or is not current."""
        record = await self._db.scalar(
            select(CandidateRecord).where(
                CandidateRecord.id == record_id, CandidateRecord.is_current.is_(True)
            )
        )
        if record is None:
            return None
        facts = await self._current_facts_for([record.id])
        return build_profile(record, facts[record.id])

    # --- C2: AI-usable notes ----------------------------------------------------

    async def ai_usable_notes(self, *, record_id: uuid.UUID) -> AiUsableNotes:
        """The record's AI-usable notes and their fingerprint (6.1, 6.4).

        Empty with fingerprint ``"none"`` until spec 6 creates the notes table.
        """
        if not NOTES_TABLE_EXISTS:
            return AiUsableNotes(record_id=record_id)
        rows = (await self._db.execute(AI_USABLE_NOTES_QUERY, {"record_id": record_id})).all()
        notes = tuple(
            AiUsableNote(note_id=row.note_id, text=row.text, updated_at=row.updated_at)
            for row in rows
        )
        return AiUsableNotes(record_id=record_id, notes=notes, fingerprint=notes_fingerprint(notes))

    # --- C6: override timeline event --------------------------------------------

    async def append_override_event(self, *, event: OverrideEvent) -> None:
        """Record ``match_override_recommended`` once per ``idempotency_key`` (4.5, 3.7).

        A repeated key is a no-op success, so ai-matching-service may retry freely.
        The record row is locked first so two concurrent deliveries serialize; the
        entry commits here. Unknown or non-current record -> NotFound.
        """
        record = await self._db.scalar(
            select(CandidateRecord)
            .where(CandidateRecord.id == event.record_id, CandidateRecord.is_current.is_(True))
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if record is None:
            await self._db.rollback()
            raise NotFound("No current candidate record exists for this identifier.")
        duplicate = await self._db.scalar(
            select(CandidateTimelineEntry.id).where(
                CandidateTimelineEntry.record_id == record.id,
                CandidateTimelineEntry.event_type == TimelineEventType.MATCH_OVERRIDE_RECOMMENDED,
                CandidateTimelineEntry.detail.op("->>")("idempotency_key") == event.idempotency_key,
            )
        )
        if duplicate is not None:
            await self._db.rollback()  # release the row lock; nothing changed
            return
        await self._timeline.append(
            record_id=record.id,
            event_type=TimelineEventType.MATCH_OVERRIDE_RECOMMENDED,
            from_state=None,
            to_state=None,
            actor_id=event.actor_id,
            at=self._clock(),
            detail={**event.detail, "idempotency_key": event.idempotency_key},
        )
        await self._db.commit()
