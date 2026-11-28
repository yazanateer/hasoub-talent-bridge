"""Request and response shapes (4.5, 5.5, 6.5, 7.9, 7.10, 11.8, 12.8, NFR 2.4)."""

import uuid

import pytest
from pydantic import BaseModel, ValidationError

from app.models.enums import ApplicationStatus
from app.schemas import admin, candidate, common, contract
from app.schemas.admin import (
    AdminApplicationPage,
    ApplicationAdminDetail,
    ApplicationAdminListItem,
    TimelineAdminRead,
)
from app.schemas.candidate import (
    ApplicationCandidateRead,
    ApplyIn,
    ApplyResult,
    StatusChangeIn,
    TimelineCandidateRead,
)
from app.schemas.contract import (
    AppliedJobsIn,
    AppliedJobsRead,
    ReferralCountsIn,
    ReferralCountsRead,
)

ADMIN_ONLY = {
    "candidate_account_id",
    "needs_attention",
    "submission_marker_at",
    "candidate",
    "candidate_details_available",
    "placement_status",
    "timeline",
    "actor_id",
    "is_override",
}


def _all_models() -> list[type[BaseModel]]:
    found: list[type[BaseModel]] = []
    for module in (admin, candidate, common, contract):
        for value in vars(module).values():
            if isinstance(value, type) and issubclass(value, BaseModel) and value is not BaseModel:
                found.append(value)
    return found


@pytest.mark.parametrize(
    ("model", "body"),
    [
        (ApplyIn, {"job_id": str(uuid.uuid4())}),
        (StatusChangeIn, {"status": "Submitted"}),
        (ReferralCountsIn, {"job_ids": [str(uuid.uuid4())]}),
        (AppliedJobsIn, {"account_ids": [str(uuid.uuid4())]}),
    ],
)
def test_request_bodies_forbid_unknown_fields(
    model: type[BaseModel], body: dict[str, object]
) -> None:
    model.model_validate(body)
    for extra in ("role", "candidate_account_id", "account_id", "lifecycle_state", "is_open"):
        with pytest.raises(ValidationError):
            model.model_validate({**body, extra: "x"})


@pytest.mark.parametrize(
    "status", [s for s in ApplicationStatus if s is not ApplicationStatus.STALE]
)
def test_status_body_accepts_every_status_but_stale(status: ApplicationStatus) -> None:
    assert StatusChangeIn.model_validate({"status": status.value}).status is status


@pytest.mark.parametrize("value", ["Stale", "stale", "Ghosted", "", None, 3])
def test_status_body_rejects_stale_and_unknown_values(value: object) -> None:
    with pytest.raises(ValidationError):
        StatusChangeIn.model_validate({"status": value})


def test_status_body_takes_nothing_but_the_status() -> None:
    assert set(StatusChangeIn.model_fields) == {"status"}
    assert set(ApplyIn.model_fields) == {"job_id"}


def test_candidate_schemas_carry_no_admin_only_field() -> None:
    for model in (ApplicationCandidateRead, ApplyResult, TimelineCandidateRead):
        assert not set(model.model_fields) & ADMIN_ONLY, model.__name__
    assert set(TimelineCandidateRead.model_fields) == {
        "from_status",
        "to_status",
        "actor_kind",
        "created_at",
    }


def test_admin_and_candidate_representations_are_separate_schemas() -> None:
    assert not issubclass(ApplicationAdminListItem, ApplicationCandidateRead)
    assert not issubclass(ApplicationCandidateRead, ApplicationAdminListItem)
    assert {"candidate_account_id", "needs_attention", "candidate"} <= set(
        ApplicationAdminListItem.model_fields
    )
    assert {"placement_status", "timeline"} <= set(ApplicationAdminDetail.model_fields)
    assert {"actor_id", "is_override"} <= set(TimelineAdminRead.model_fields)
    assert "active_count" in AdminApplicationPage.model_fields


def test_no_schema_has_a_score_note_or_assessment_field() -> None:
    banned = ("score", "band", "explanation", "note", "assessment", "write_up", "email", "phone")
    for model in _all_models():
        for name in model.model_fields:
            assert not any(word in name for word in banned), f"{model.__name__}.{name}"


def test_referral_counts_bounds() -> None:
    ids = [str(uuid.uuid4()) for _ in range(101)]
    assert len(ReferralCountsIn.model_validate({"job_ids": ids[:100]}).job_ids) == 100
    for bad in ([], ids, ["not-a-uuid"]):
        with pytest.raises(ValidationError):
            ReferralCountsIn.model_validate({"job_ids": bad})


def test_referral_counts_response_is_integers_only() -> None:
    assert set(ReferralCountsRead.model_fields) == {"counts"}
    job = uuid.uuid4()
    assert ReferralCountsRead(counts={job: 2}).model_dump(mode="json") == {"counts": {str(job): 2}}
    with pytest.raises(ValidationError):
        ReferralCountsRead.model_validate({"counts": {str(job): "many"}})


def test_applied_jobs_bounds() -> None:
    ids = [str(uuid.uuid4()) for _ in range(101)]
    assert len(AppliedJobsIn.model_validate({"account_ids": ids[:100]}).account_ids) == 100
    for bad in ([], ids, ["not-a-uuid"]):
        with pytest.raises(ValidationError):
            AppliedJobsIn.model_validate({"account_ids": bad})
    with pytest.raises(ValidationError):
        AppliedJobsIn.model_validate({"account_ids": ids[:1], "extra": True})


def test_applied_jobs_response_is_identifiers_only() -> None:
    assert set(AppliedJobsRead.model_fields) == {"applied"}
    account, job = uuid.uuid4(), uuid.uuid4()
    dumped = AppliedJobsRead(applied={account: [job]}).model_dump(mode="json")
    assert dumped == {"applied": {str(account): [str(job)]}}
    with pytest.raises(ValidationError):
        AppliedJobsRead.model_validate({"applied": {str(account): ["Submitted"]}})
