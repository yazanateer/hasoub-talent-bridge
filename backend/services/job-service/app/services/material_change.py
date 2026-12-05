"""Material changes and review-state assignment (external-job-feed Requirements 11.7,
13.1, 13.2, 13.7, 13.8, 17.3, 17.4).

A version is compared with the *last decided* version of the same External_Job: the
newest other version whose Review_Status is ``Approved`` or ``Rejected``. Only the
nine Material_Fields count (title, location, workplace type, employment type,
seniority, description, requirements, preferred qualifications, Apply_URL); a
closing date is not one, so a closing-date-only change copies the decision and is
handled by Presence and expiry (13.7, Requirement 14).

The Review_Item of an External_Job is its *current* (newest) version while that
version is ``Pending_Review``. A newer version therefore replaces an older pending
one simply by being newer: the older version keeps its row, its Provenance and its
status in history, and the External_Job still has one Review_Item (13.8).

Review_Status comes only from stored HL_Admin decisions: ``Pending_Review`` when
there is nothing to copy, or a copy of the last decision. Normalized_Job content
and warnings never set it (11.7).
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import SYSTEM_ACTOR_ID, RejectionReason, ReviewKind, ReviewStatus
from app.models.external_job_history import ExternalJobReviewHistory
from app.models.external_job_version import ExternalJobVersion

SINGLE_MATERIAL_FIELDS = (
    "title",
    "location",
    "workplace_type",
    "employment_type",
    "seniority",
    "description",
)
LIST_MATERIAL_FIELDS = ("requirements", "preferred_qualifications")
MATERIAL_FIELDS = (*SINGLE_MATERIAL_FIELDS, *LIST_MATERIAL_FIELDS, "apply_url")
DECIDED = (ReviewStatus.APPROVED, ReviewStatus.REJECTED)


class ReviewOutcome(StrEnum):
    NEW = "new"  # no decided version: a new Review_Item
    CHANGE = "change"  # material change from an Approved version
    CHANGE_OF_REJECTED = "change_of_rejected"  # material change from a Rejected version
    COPIED = "copied"  # no material change: the last decision is copied
    CLOSING_DATE_ONLY = "closing_date_only"  # copied; only the closing date differs


@dataclass(frozen=True)
class ReviewAssignment:
    outcome: ReviewOutcome
    last_decided: ExternalJobVersion | None
    changed_fields: tuple[str, ...]

    @property
    def is_review_item(self) -> bool:
        return self.outcome in (
            ReviewOutcome.NEW,
            ReviewOutcome.CHANGE,
            ReviewOutcome.CHANGE_OF_REJECTED,
        )


def _fold(value: Any) -> str:
    return " ".join(str(value or "").split()).casefold()


def _value(normalized: Mapping[str, Any] | None, name: str) -> Any:
    if not normalized:
        return None
    field = normalized.get(name)
    return field.get("value") if isinstance(field, Mapping) else None


def _items(normalized: Mapping[str, Any] | None, name: str) -> frozenset[str]:
    if not normalized:
        return frozenset()
    items = normalized.get(name) or []
    return frozenset(
        _fold(item.get("value"))
        for item in items
        if isinstance(item, Mapping) and item.get("value")
    )


def material_values(normalized: Mapping[str, Any] | None, apply_url: str | None) -> dict[str, Any]:
    """The comparable form of the nine Material_Fields: whitespace and case folded,
    list order ignored."""
    values: dict[str, Any] = {
        name: _fold(_value(normalized, name)) for name in SINGLE_MATERIAL_FIELDS
    }
    values.update({name: _items(normalized, name) for name in LIST_MATERIAL_FIELDS})
    values["apply_url"] = (apply_url or "").strip()
    return values


def changed_material_fields(
    before: Mapping[str, Any] | None,
    after: Mapping[str, Any] | None,
    *,
    before_apply_url: str | None,
    after_apply_url: str | None,
) -> tuple[str, ...]:
    """The Material_Fields that differ, in Material_Field order."""
    a = material_values(before, before_apply_url)
    b = material_values(after, after_apply_url)
    return tuple(name for name in MATERIAL_FIELDS if a[name] != b[name])


def is_material_change(
    before: Mapping[str, Any] | None,
    after: Mapping[str, Any] | None,
    *,
    before_apply_url: str | None = None,
    after_apply_url: str | None = None,
) -> bool:
    return bool(
        changed_material_fields(
            before, after, before_apply_url=before_apply_url, after_apply_url=after_apply_url
        )
    )


async def last_decided_version(
    db: AsyncSession, *, external_job_id: uuid.UUID, exclude_version_id: uuid.UUID
) -> ExternalJobVersion | None:
    return await db.scalar(
        select(ExternalJobVersion)
        .where(
            ExternalJobVersion.external_job_id == external_job_id,
            ExternalJobVersion.id != exclude_version_id,
            ExternalJobVersion.review_status.in_(DECIDED),
        )
        .order_by(ExternalJobVersion.created_at.desc(), ExternalJobVersion.id.desc())
        .limit(1)
    )


async def last_rejection(
    db: AsyncSession, version_id: uuid.UUID
) -> ExternalJobReviewHistory | None:
    """The newest rejection recorded for ``version_id``, for its reason (17.4)."""
    return await db.scalar(
        select(ExternalJobReviewHistory)
        .where(
            ExternalJobReviewHistory.external_job_version_id == version_id,
            ExternalJobReviewHistory.to_status == ReviewStatus.REJECTED,
        )
        .order_by(ExternalJobReviewHistory.created_at.desc(), ExternalJobReviewHistory.id.desc())
        .limit(1)
    )


async def assign_review_state(
    db: AsyncSession, version: ExternalJobVersion, *, now: datetime
) -> ReviewAssignment:
    """Set ``version``'s Review_Status and kind once its Normalization succeeded.

    Runs in the caller's transaction. A copied decision appends a review-history row
    by the System_Actor that carries the copied reason; a Review_Item appends none
    (it stays ``Pending_Review``, the state it was created in).
    """
    last = await last_decided_version(
        db, external_job_id=version.external_job_id, exclude_version_id=version.id
    )
    # ``review_kind`` is set before Normalization only for a job returning from
    # Expired: a new Review_Item whatever was decided before (14.8).
    if last is None or version.review_kind is ReviewKind.NEW:
        version.review_status = ReviewStatus.PENDING_REVIEW
        version.review_kind = ReviewKind.NEW
        await db.flush()
        return ReviewAssignment(ReviewOutcome.NEW, last, ())
    changed = changed_material_fields(
        last.normalized_job,
        version.normalized_job,
        before_apply_url=last.apply_url,
        after_apply_url=version.apply_url,
    )
    if changed:
        version.review_status = ReviewStatus.PENDING_REVIEW
        version.review_kind = (
            ReviewKind.CHANGE
            if last.review_status is ReviewStatus.APPROVED
            else ReviewKind.CHANGE_OF_REJECTED
        )
        await db.flush()
        outcome = (
            ReviewOutcome.CHANGE
            if version.review_kind is ReviewKind.CHANGE
            else ReviewOutcome.CHANGE_OF_REJECTED
        )
        return ReviewAssignment(outcome, last, changed)

    closing_changed = _value(last.normalized_job, "closing_date") != _value(
        version.normalized_job, "closing_date"
    )
    reason: RejectionReason | None = None
    if last.review_status is ReviewStatus.REJECTED:
        rejection = await last_rejection(db, last.id)
        reason = rejection.reason_code if rejection is not None else None
    previous_status = version.review_status
    version.review_status = last.review_status
    version.review_kind = None
    db.add(
        ExternalJobReviewHistory(
            external_job_version_id=version.id,
            actor_id=SYSTEM_ACTOR_ID,
            from_status=previous_status,
            to_status=last.review_status,
            reason_code=reason,
            note=None,
            changed_fields=None,
            created_at=now,
        )
    )
    await db.flush()
    outcome = ReviewOutcome.CLOSING_DATE_ONLY if closing_changed else ReviewOutcome.COPIED
    return ReviewAssignment(outcome, last, ())
