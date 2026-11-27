"""The two internal contract inputs (admin-dashboard-and-analytics design)."""

import uuid

import pytest
from pydantic import BaseModel, ValidationError

from app.models.enums import MAX_BATCH_IDS
from app.schemas.dashboard import (
    ApplicationAttentionItem,
    ApplicationStatusCounts,
    CandidateActivityIn,
    JobApplicationCountsIn,
)

PRIVATE_KEYS = {"email", "contact_email", "phone_number", "write_up", "note", "body"}


@pytest.mark.parametrize("model", [JobApplicationCountsIn, CandidateActivityIn])
def test_inputs_need_at_least_one_and_at_most_the_batch_size(model: type) -> None:
    field = "job_ids" if model is JobApplicationCountsIn else "account_ids"
    with pytest.raises(ValidationError):
        model(**{field: []})
    with pytest.raises(ValidationError):
        model(**{field: [uuid.uuid4() for _ in range(MAX_BATCH_IDS + 1)]})
    assert model(**{field: [uuid.uuid4() for _ in range(MAX_BATCH_IDS)]})


@pytest.mark.parametrize("model", [JobApplicationCountsIn, CandidateActivityIn])
def test_inputs_refuse_unknown_keys(model: type) -> None:
    field = "job_ids" if model is JobApplicationCountsIn else "account_ids"
    with pytest.raises(ValidationError):
        model(**{field: [uuid.uuid4()], "extra": 1})


@pytest.mark.parametrize("model", [ApplicationAttentionItem, ApplicationStatusCounts])
def test_admin_schemas_have_no_private_fields(model: type[BaseModel]) -> None:
    assert not PRIVATE_KEYS & set(model.model_fields)
