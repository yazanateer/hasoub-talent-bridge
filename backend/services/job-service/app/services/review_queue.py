"""The Review_Queue: list, count, detail, approve, reject and Normalization retry
(external-job-feed Requirements 8.4, 8.7, 10.12, 12.5, 12.6, 13.3-13.6, 14.4, 15, 16, 17,
21.2, 21.6).

A Review_Item is the *current* (newest) External_Job_Version of an External_Job while
it is ``Normalized``, ``Pending_Review`` and not ``Expired``; its id is the version
id. A newer version therefore replaces an older pending one (13.8), a version that
is not normalized stays in the separate needs-processing list (10.12), and an
expired one leaves the queue but stays in history (14.4).

Every method re-checks ``Role.HL_ADMIN`` (20.4). Responses carry no Candidate,
Referrer or application data (15.4); source content is returned only here (8.7).

Approval builds a ``JobCreateIn`` from the Normalized_Job and the HL_Admin's
values and calls the existing ``JobService.create`` (or ``patch`` for a change
review of an open Linked_Job) inside the same transaction that writes the
linkage, the decision and the history row (16.7); a Job-rule failure leaves
everything as it was (16.8). Nothing here approves on its own (16.10).
"""

import base64
import binascii
import json
import uuid
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import and_, cast, exists, func, literal, or_, select
from sqlalchemy.dialects.postgresql import JSONPATH
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.clock import Clock, utc_today, utcnow
from app.models.duplicate_flag import DuplicateFlag
from app.models.enums import (
    MAX_PAGE_SIZE,
    SYSTEM_ACTOR_ID,
    DuplicateOtherKind,
    DuplicateStrength,
    EmploymentType,
    JobSource,
    JobStatus,
    NormalizationStatus,
    Presence,
    Provider,
    ReviewKind,
    ReviewStatus,
    Seniority,
    SkillKind,
)
from app.models.external_company import ExternalCompany
from app.models.external_job import ExternalJob
from app.models.external_job_history import ExternalJobReviewHistory
from app.models.external_job_version import ExternalJobVersion
from app.models.external_source import ExternalSource
from app.models.job import Job
from app.schemas.common import Page
from app.schemas.external_jobs import (
    DuplicateFlagOut,
    FieldDiffOut,
    NeedsProcessingItemOut,
    NormalizedJobFieldsOut,
    PreviousRejectionOut,
    ProvenanceOut,
    ReviewApproveIn,
    ReviewCountOut,
    ReviewHistoryEntryOut,
    ReviewItemDetailOut,
    ReviewItemListOut,
    ReviewRejectIn,
)
from app.schemas.job_input import JobCreateIn, JobPatchIn
from app.services.errors import (
    DuplicateConfirmationRequired,
    Forbidden,
    NotFound,
    ReviewItemConflict,
    ReviewItemExpired,
    ValidationFailed,
)
from app.services.job_rules import JobScope
from app.services.job_transitions import ActorKind
from app.services.jobs import Actor, JobService, skills_of
from app.services.material_change import (
    LIST_MATERIAL_FIELDS,
    MATERIAL_FIELDS,
    changed_material_fields,
    last_decided_version,
    last_rejection,
)
from app.services.session import Role, Session

Normalizer = Callable[[uuid.UUID], Awaitable[bool]]

# The values the Job needs and the Normalized_Job may lack (15.6, 16.5).
NEEDS_VALUE_FIELDS = ("employment_type", "seniority", "location")
_STRENGTH_ORDER = {DuplicateStrength.STRONG: 0, DuplicateStrength.POSSIBLE: 1}


@dataclass(frozen=True)
class ReviewFilters:
    company_id: uuid.UUID | None = None
    provider: Provider | None = None
    source_id: uuid.UUID | None = None
    kind: ReviewKind | None = None
    duplicate_strength: DuplicateStrength | None = None
    has_warnings: bool | None = None


@dataclass(frozen=True)
class ReviewPageRequest:
    limit: int = 50
    cursor: str | None = None


def _encode(created_at: datetime, version_id: uuid.UUID) -> str:
    raw = json.dumps({"c": created_at.isoformat(), "i": str(version_id)}, separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def _decode(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode()))
        created_at = datetime.fromisoformat(data["c"])
        if created_at.tzinfo is None:
            raise ValueError("naive timestamp")
        return created_at, uuid.UUID(data["i"])
    except (ValueError, KeyError, TypeError, binascii.Error, json.JSONDecodeError) as exc:
        raise ValidationFailed(["cursor"], "The cursor is not valid.") from exc


def _value(normalized: Mapping[str, Any] | None, name: str) -> str | None:
    field = (normalized or {}).get(name)
    found = field.get("value") if isinstance(field, Mapping) else None
    return found if isinstance(found, str) and found.strip() else None


def _items(normalized: Mapping[str, Any] | None, name: str) -> list[str]:
    out: list[str] = []
    for item in (normalized or {}).get(name) or []:
        if isinstance(item, Mapping) and isinstance(item.get("value"), str):
            out.append(item["value"])
    return out


def _has_warnings(normalized: Mapping[str, Any] | None) -> bool:
    if not normalized:
        return False
    if normalized.get("warnings"):
        return True
    for value in normalized.values():
        fields = value if isinstance(value, list) else [value]
        if any(isinstance(f, Mapping) and f.get("warnings") for f in fields):
            return True
    return False


def needs_value(normalized: Mapping[str, Any] | None) -> list[str]:
    """The Job fields the Normalized_Job cannot fill (15.6, 16.5)."""
    missing = []
    if _value(normalized, "employment_type") not in {e.value for e in EmploymentType}:
        missing.append("employment_type")
    if _value(normalized, "seniority") not in {s.value for s in Seniority}:
        missing.append("seniority")
    if _value(normalized, "location") is None and _value(normalized, "workplace_type") is None:
        missing.append("location")
    return missing


def _display(normalized: Mapping[str, Any] | None, apply_url: str | None) -> dict[str, Any]:
    values: dict[str, Any] = {
        name: _value(normalized, name) for name in MATERIAL_FIELDS if name != "apply_url"
    }
    for name in LIST_MATERIAL_FIELDS:
        values[name] = _items(normalized, name)
    values["apply_url"] = apply_url
    return values


def current_version_clause() -> Any:
    """``ExternalJobVersion`` is the newest version of its External_Job."""
    newer = aliased(ExternalJobVersion)
    return ~exists().where(
        newer.external_job_id == ExternalJobVersion.external_job_id,
        or_(
            newer.created_at > ExternalJobVersion.created_at,
            and_(
                newer.created_at == ExternalJobVersion.created_at,
                newer.id > ExternalJobVersion.id,
            ),
        ),
    )


def queue_clause() -> Any:
    return and_(
        ExternalJobVersion.review_status == ReviewStatus.PENDING_REVIEW,
        ExternalJobVersion.normalization_status == NormalizationStatus.NORMALIZED,
        ExternalJobVersion.presence != Presence.EXPIRED,
        current_version_clause(),
    )


class ReviewQueueService:
    def __init__(
        self,
        db: AsyncSession,
        *,
        open_ended_expiry_days: int,
        max_normalization_attempts: int,
        normalizer: Normalizer | None = None,
        clock: Clock = utcnow,
    ) -> None:
        self._db = db
        self._open_ended_expiry_days = open_ended_expiry_days
        self._max_attempts = max_normalization_attempts
        self._normalizer = normalizer
        self._clock = clock
        self._jobs = JobService(db, clock)

    # -- reads ------------------------------------------------------------------

    def _filtered(self, statement: Any, filters: ReviewFilters) -> Any:
        if filters.company_id is not None:
            statement = statement.where(ExternalJob.external_company_id == filters.company_id)
        if filters.provider is not None:
            statement = statement.where(ExternalSource.provider == filters.provider)
        if filters.source_id is not None:
            statement = statement.where(ExternalJob.external_source_id == filters.source_id)
        if filters.kind is not None:
            kinds = (
                (ReviewKind.CHANGE, ReviewKind.CHANGE_OF_REJECTED)
                if filters.kind is ReviewKind.CHANGE
                else (filters.kind,)
            )
            statement = statement.where(ExternalJobVersion.review_kind.in_(kinds))
        if filters.duplicate_strength is not None:
            statement = statement.where(
                exists().where(
                    DuplicateFlag.external_job_version_id == ExternalJobVersion.id,
                    DuplicateFlag.strength == filters.duplicate_strength,
                )
            )
        if filters.has_warnings is not None:
            # A top-level warning, or a warning on any field or list item (15.1).
            warned: Any = or_(
                *(
                    func.jsonb_path_exists(
                        ExternalJobVersion.normalized_job, cast(literal(path), JSONPATH)
                    )
                    for path in ("$.warnings[0]", "$.*.warnings[0]", "$.*[*].warnings[0]")
                )
            )
            statement = statement.where(warned if filters.has_warnings else ~warned)
        return statement

    def _base(self) -> Any:
        return (
            select(ExternalJobVersion, ExternalJob, ExternalSource, ExternalCompany)
            .join(ExternalJob, ExternalJob.id == ExternalJobVersion.external_job_id)
            .join(ExternalSource, ExternalSource.id == ExternalJob.external_source_id)
            .join(ExternalCompany, ExternalCompany.id == ExternalJob.external_company_id)
        )

    async def list_queue(
        self, *, session: Session, filters: ReviewFilters, page: ReviewPageRequest
    ) -> Page[ReviewItemListOut]:
        """Review_Items oldest first, in keyset pages (15.1, 15.2)."""
        self._authorize(session)
        limit = max(1, min(page.limit, MAX_PAGE_SIZE))
        statement = self._filtered(self._base().where(queue_clause()), filters)
        if page.cursor:
            created_at, version_id = _decode(page.cursor)
            statement = statement.where(
                or_(
                    ExternalJobVersion.created_at > created_at,
                    and_(
                        ExternalJobVersion.created_at == created_at,
                        ExternalJobVersion.id > version_id,
                    ),
                )
            )
        rows = (
            await self._db.execute(
                statement.order_by(ExternalJobVersion.created_at, ExternalJobVersion.id).limit(
                    limit + 1
                )
            )
        ).all()
        strengths = await self._strongest_flags([row[0].id for row in rows[:limit]])
        items = [
            ReviewItemListOut(
                id=version.id,
                external_job_id=job.id,
                title=_value(version.normalized_job, "title") or version.title,
                company=company.display_name,
                provider=source.provider,
                location=_value(version.normalized_job, "location") or version.location_text,
                kind=version.review_kind or ReviewKind.NEW,
                first_seen_at=job.first_seen_at,
                queued_at=version.created_at,
                duplicate_strength=strengths.get(version.id),
                has_warnings=_has_warnings(version.normalized_job),
            )
            for version, job, source, company in rows[:limit]
        ]
        next_cursor = None
        if len(rows) > limit:
            last = rows[limit - 1][0]
            next_cursor = _encode(last.created_at, last.id)
        return Page[ReviewItemListOut](items=items, next_cursor=next_cursor)

    async def count(self, *, session: Session) -> ReviewCountOut:
        """The number of Review_Items (15.5)."""
        self._authorize(session)
        total = await self._db.scalar(
            select(func.count()).select_from(ExternalJobVersion).where(queue_clause())
        )
        return ReviewCountOut(count=int(total or 0))

    async def needs_processing(self, *, session: Session) -> list[NeedsProcessingItemOut]:
        """Current versions whose Normalization is Pending or Failed (10.12)."""
        self._authorize(session)
        rows = (
            await self._db.execute(
                self._base()
                .where(
                    ExternalJobVersion.normalization_status.in_(
                        (NormalizationStatus.PENDING, NormalizationStatus.FAILED)
                    ),
                    ExternalJobVersion.presence != Presence.EXPIRED,
                    current_version_clause(),
                )
                .order_by(ExternalJobVersion.created_at, ExternalJobVersion.id)
                .limit(MAX_PAGE_SIZE)
            )
        ).all()
        return [
            NeedsProcessingItemOut(
                id=version.id,
                external_job_id=job.id,
                title=version.title,
                company=company.display_name,
                provider=source.provider,
                normalization_status=version.normalization_status,
                normalization_attempts=version.normalization_attempts,
                needs_manual_retry=version.normalization_attempts >= self._max_attempts,
                created_at=version.created_at,
            )
            for version, job, source, company in rows
        ]

    async def read(self, *, session: Session, review_item_id: uuid.UUID) -> ReviewItemDetailOut:
        """The Normalized_Job beside the source, with everything a decision needs (15.3)."""
        self._authorize(session)
        row = (
            await self._db.execute(self._base().where(ExternalJobVersion.id == review_item_id))
        ).one_or_none()
        if row is None:
            raise NotFound()
        version, job, source, company = row
        normalized = version.normalized_job
        last = await last_decided_version(
            self._db, external_job_id=job.id, exclude_version_id=version.id
        )
        differences: list[FieldDiffOut] = []
        previous_rejection = None
        if version.review_kind in (ReviewKind.CHANGE, ReviewKind.CHANGE_OF_REJECTED) and last:
            before = _display(last.normalized_job, last.apply_url)
            after = _display(normalized, version.apply_url)
            differences = [
                FieldDiffOut(field=name, before=before[name], after=after[name])
                for name in changed_material_fields(
                    last.normalized_job,
                    normalized,
                    before_apply_url=last.apply_url,
                    after_apply_url=version.apply_url,
                )
            ]
            if version.review_kind is ReviewKind.CHANGE_OF_REJECTED:
                rejection = await last_rejection(self._db, last.id)
                if rejection is not None:
                    previous_rejection = PreviousRejectionOut(
                        reason_code=rejection.reason_code,
                        note=rejection.note,
                        rejected_at=rejection.created_at,
                    )
        linked = await self._db.get(Job, job.linked_job_id) if job.linked_job_id else None
        linked_diff: list[FieldDiffOut] = []
        if linked is not None and normalized:
            proposed = self._proposed(version, company, ReviewApproveIn())
            current: dict[str, Any] = {
                "title": linked.title,
                "location": linked.location,
                "is_remote": linked.is_remote,
                "employment_type": str(linked.employment_type),
                "seniority": str(linked.seniority),
                "description": linked.description,
                "required_skills": list(skills_of(linked, SkillKind.REQUIRED)),
                "nice_to_have_skills": list(skills_of(linked, SkillKind.NICE_TO_HAVE)),
                "application_link": linked.application_link,
            }
            for name, was in current.items():
                will = proposed.get(name)
                if will is not None and _comparable(was) != _comparable(will):
                    linked_diff.append(
                        FieldDiffOut(field=name, before=_shown(was), after=_shown(will))
                    )
        history = (
            await self._db.scalars(
                select(ExternalJobReviewHistory)
                .join(
                    ExternalJobVersion,
                    ExternalJobVersion.id == ExternalJobReviewHistory.external_job_version_id,
                )
                .where(ExternalJobVersion.external_job_id == job.id)
                .order_by(ExternalJobReviewHistory.created_at, ExternalJobReviewHistory.id)
            )
        ).all()
        return ReviewItemDetailOut(
            id=version.id,
            external_job_id=job.id,
            review_status=version.review_status,
            review_kind=version.review_kind,
            presence=version.presence,
            normalization_status=version.normalization_status,
            normalized_job=(
                NormalizedJobFieldsOut.model_validate(normalized) if normalized else None
            ),
            source_content=version.source_content,
            provenance=ProvenanceOut(
                provider=source.provider,
                external_company_id=company.id,
                external_company=company.display_name,
                external_source_id=source.id,
                provider_job_key=job.provider_job_key,
                canonical_source_url=version.canonical_source_url,
                apply_url=version.apply_url,
                posted_at=version.posted_at,
                updated_at_source=version.updated_at_source,
                first_seen_at=job.first_seen_at,
                last_seen_at=job.last_seen_at,
                ingestion_run_id=version.ingestion_run_id,
                source_content_truncated=version.source_content_truncated,
                source_content_deleted=version.source_content is None,
            ),
            duplicate_flags=await self._flags(version.id),
            differences_from_last_decision=differences,
            differences_from_linked_job=linked_diff,
            needs_value=needs_value(normalized) if normalized else list(NEEDS_VALUE_FIELDS),
            previous_rejection=previous_rejection,
            linked_job_id=job.linked_job_id,
            history=[
                ReviewHistoryEntryOut(
                    id=h.id,
                    external_job_version_id=h.external_job_version_id,
                    actor_id=h.actor_id,
                    actor_is_system=h.actor_id == SYSTEM_ACTOR_ID,
                    from_status=h.from_status,
                    to_status=h.to_status,
                    reason_code=h.reason_code,
                    note=h.note,
                    changed_fields=list(h.changed_fields) if h.changed_fields else None,
                    created_at=h.created_at,
                )
                for h in history
            ],
        )

    # -- decisions --------------------------------------------------------------

    async def approve(
        self, *, session: Session, review_item_id: uuid.UUID, body: ReviewApproveIn
    ) -> ReviewItemDetailOut:
        self._authorize(session)
        try:
            version, job, company = await self._lock_item(review_item_id, approving=True)
            flags = (
                await self._db.scalars(
                    select(DuplicateFlag).where(DuplicateFlag.external_job_version_id == version.id)
                )
            ).all()
            if flags and not body.confirm_duplicates:
                raise DuplicateConfirmationRequired(version.review_status.value)
            missing = [
                name for name in needs_value(version.normalized_job) if not _supplied(body, name)
            ]
            if missing:
                raise ValidationFailed(missing, "Supply a value for each missing field.")
            proposed = self._proposed(version, company, body)
            defaults = self._proposed(version, company, ReviewApproveIn())
            changed = sorted(
                name
                for name in proposed
                if name in body.model_fields_set and proposed[name] != defaults.get(name)
            )
            actor = Actor(account_id=session.account_id, kind=ActorKind.HL_ADMIN)
            today = utc_today(self._clock)
            linked = await self._db.get(Job, job.linked_job_id) if job.linked_job_id else None
            if (
                version.review_kind is ReviewKind.CHANGE
                and linked is not None
                and linked.status is not JobStatus.CLOSED
            ):
                # A change review updates the Linked_Job through the Job edit rules (13.5).
                patch = {k: v for k, v in proposed.items() if k != "company_name"}
                if "expiry_date" not in body.model_fields_set and not _closing(version):
                    patch.pop("expiry_date")
                await self._jobs.patch(
                    actor=actor,
                    scope=JobScope(today=today),
                    job_id=linked.id,
                    body=JobPatchIn.model_validate(patch),
                    commit=False,
                )
            else:
                created = await self._jobs.create(
                    actor=actor,
                    source=JobSource.HL_POSTED,
                    body=JobCreateIn.model_validate(proposed),
                    commit=False,
                )
                job.linked_job_id = created.id
                job.updated_at = self._clock()
            now = self._clock()
            for flag in flags:
                flag.confirmed_by = session.account_id
            self._record(version, session.account_id, ReviewStatus.APPROVED, now, changed=changed)
            await self._db.commit()
        except Exception:
            await self._db.rollback()
            raise
        return await self.read(session=session, review_item_id=review_item_id)

    async def reject(
        self, *, session: Session, review_item_id: uuid.UUID, body: ReviewRejectIn
    ) -> ReviewItemDetailOut:
        """Reject with a reason; no Job is created and a Linked_Job stays open (17)."""
        self._authorize(session)
        try:
            version, _, _ = await self._lock_item(review_item_id, approving=False)
            self._record(
                version,
                session.account_id,
                ReviewStatus.REJECTED,
                self._clock(),
                reason=body,
            )
            await self._db.commit()
        except Exception:
            await self._db.rollback()
            raise
        return await self.read(session=session, review_item_id=review_item_id)

    async def retry_normalization(
        self, *, session: Session, review_item_id: uuid.UUID
    ) -> ReviewItemDetailOut:
        """A manual retry of a ``Failed`` (or exhausted) version: its attempt counter is
        reset and Normalization runs again through the same client (10.11, 10.12)."""
        self._authorize(session)
        version = await self._db.scalar(
            select(ExternalJobVersion)
            .where(ExternalJobVersion.id == review_item_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if version is None:
            raise NotFound()
        if version.normalization_status is NormalizationStatus.NORMALIZED:
            await self._db.rollback()
            raise ReviewItemConflict(
                version.review_status.value, "This item has already been processed."
            )
        version.normalization_status = NormalizationStatus.PENDING
        version.normalization_attempts = 0
        await self._db.commit()
        if self._normalizer is not None:
            await self._normalizer(version.id)
        self._db.expire_all()
        return await self.read(session=session, review_item_id=review_item_id)

    # -- helpers ----------------------------------------------------------------

    @staticmethod
    def _authorize(session: Session) -> None:
        if session.role is not Role.HL_ADMIN:
            raise Forbidden()

    async def _lock_item(
        self, version_id: uuid.UUID, *, approving: bool
    ) -> tuple[ExternalJobVersion, ExternalJob, ExternalCompany]:
        """Lock the version and re-check it is still a Review_Item (16.9, 14.4)."""
        version = await self._db.scalar(
            select(ExternalJobVersion)
            .where(ExternalJobVersion.id == version_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if version is None:
            raise NotFound()
        if version.review_status is not ReviewStatus.PENDING_REVIEW:
            raise ReviewItemConflict(version.review_status.value)
        if version.normalization_status is not NormalizationStatus.NORMALIZED:
            raise ReviewItemConflict(
                version.review_status.value, "This item has not been processed yet."
            )
        newer = await self._db.scalar(
            select(ExternalJobVersion.id).where(
                ExternalJobVersion.external_job_id == version.external_job_id,
                ExternalJobVersion.created_at > version.created_at,
            )
        )
        if newer is not None:
            raise ReviewItemConflict(
                version.review_status.value, "A newer version of this job replaced this item."
            )
        if approving and version.presence is Presence.EXPIRED:
            raise ReviewItemExpired(version.review_status.value)
        job = await self._db.get(ExternalJob, version.external_job_id)
        assert job is not None
        company = await self._db.get(ExternalCompany, job.external_company_id)
        assert company is not None
        return version, job, company

    def _record(
        self,
        version: ExternalJobVersion,
        actor_id: uuid.UUID,
        target: ReviewStatus,
        now: datetime,
        *,
        changed: Sequence[str] | None = None,
        reason: ReviewRejectIn | None = None,
    ) -> None:
        self._db.add(
            ExternalJobReviewHistory(
                external_job_version_id=version.id,
                actor_id=actor_id,
                from_status=version.review_status,
                to_status=target,
                reason_code=reason.reason_code if reason else None,
                note=(reason.note or None) if reason else None,
                changed_fields=list(changed) if changed is not None else None,
                created_at=now,
            )
        )
        version.review_status = target

    def _proposed(
        self, version: ExternalJobVersion, company: ExternalCompany, body: ReviewApproveIn
    ) -> dict[str, Any]:
        """The Job fields from the Normalized_Job, overridden by the HL_Admin (16.2-16.6)."""
        normalized = version.normalized_job
        workplace = _value(normalized, "workplace_type")
        closing = _closing(version)
        today = utc_today(self._clock)
        proposed: dict[str, Any] = {
            "title": _value(normalized, "title") or version.title,
            "company_name": company.display_name,
            "location": _value(normalized, "location") or "",
            "is_remote": workplace == "Remote",
            "employment_type": _value(normalized, "employment_type"),
            "seniority": _value(normalized, "seniority"),
            "description": _value(normalized, "description") or "",
            "required_skills": _items(normalized, "requirements"),
            "nice_to_have_skills": _items(normalized, "preferred_qualifications"),
            "application_link": version.apply_url or version.canonical_source_url,
            "expiry_date": closing or today + timedelta(days=self._open_ended_expiry_days),
        }
        for name in body.model_fields_set - {"confirm_duplicates"}:
            value = getattr(body, name)
            if value is not None:
                proposed[name] = value
        return proposed

    async def _strongest_flags(
        self, version_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, DuplicateStrength]:
        if not version_ids:
            return {}
        out: dict[uuid.UUID, DuplicateStrength] = {}
        for version_id, strength in await self._db.execute(
            select(DuplicateFlag.external_job_version_id, DuplicateFlag.strength).where(
                DuplicateFlag.external_job_version_id.in_(version_ids)
            )
        ):
            current = out.get(version_id)
            if current is None or _STRENGTH_ORDER[strength] < _STRENGTH_ORDER[current]:
                out[version_id] = strength
        return out

    async def _flags(self, version_id: uuid.UUID) -> list[DuplicateFlagOut]:
        flags = (
            await self._db.scalars(
                select(DuplicateFlag)
                .where(DuplicateFlag.external_job_version_id == version_id)
                .order_by(DuplicateFlag.created_at, DuplicateFlag.id)
            )
        ).all()
        out = []
        for flag in flags:
            title = company = status = None
            if flag.other_kind is DuplicateOtherKind.JOB:
                other_job = await self._db.get(Job, flag.other_id)
                if other_job is not None:
                    title, company = other_job.title, other_job.company_name
                    status = other_job.status.value
            else:
                other = await self._db.execute(
                    select(ExternalJobVersion, ExternalCompany.display_name)
                    .join(ExternalJob, ExternalJob.id == ExternalJobVersion.external_job_id)
                    .join(ExternalCompany, ExternalCompany.id == ExternalJob.external_company_id)
                    .where(ExternalJobVersion.external_job_id == flag.other_id)
                    .order_by(ExternalJobVersion.created_at.desc(), ExternalJobVersion.id.desc())
                    .limit(1)
                )
                found = other.first()
                if found is not None:
                    other_version, company = found
                    title = _value(other_version.normalized_job, "title") or other_version.title
                    status = other_version.review_status.value
            out.append(
                DuplicateFlagOut(
                    id=flag.id,
                    strength=flag.strength,
                    other_kind=flag.other_kind,
                    other_id=flag.other_id,
                    other_title=title,
                    other_company=company,
                    other_status=status,
                    signals=list(flag.signals),
                    confirmed=flag.confirmed_by is not None,
                )
            )
        return out


def _closing(version: ExternalJobVersion) -> date | None:
    value = _value(version.normalized_job, "closing_date")
    if value is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _supplied(body: ReviewApproveIn, name: str) -> bool:
    if name == "location":
        return bool((body.location or "").strip()) or body.is_remote is not None
    return getattr(body, name) is not None


def _comparable(value: Any) -> Any:
    if isinstance(value, list):
        return sorted(" ".join(str(v).split()).casefold() for v in value)
    if isinstance(value, str):
        return " ".join(value.split()).casefold()
    return value


def _shown(value: Any) -> str | list[str] | None:
    if value is None or isinstance(value, str):
        return value
    if isinstance(value, list):
        return [str(v) for v in value]
    return str(value).lower() if isinstance(value, bool) else str(value)
