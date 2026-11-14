"""Job_Read_Contract v1 fixtures, owned by job-service (referrers-and-jobs 12.9, 19.7).

Consumers (applications-external-flow, matching-and-scoring,
admin-dashboard-and-analytics) vendor copies of these files. This test fails
when the committed JSON Schema drifts from ``JobContractRead``; run with
``UPDATE_CONTRACT_FIXTURES=1`` to rewrite it so the change shows in review.
Every example must parse as the contract and respect its status semantics.
"""

import json
import os
from pathlib import Path
from typing import Any

import pytest

from app.models.enums import JobStatus
from app.schemas.common import Page
from app.schemas.job_contract import JobContractBatchRead, JobContractRead

FIXTURES = Path(__file__).with_name("fixtures")
SCHEMA_FILE = FIXTURES / "job_read_contract.v1.schema.json"


def _load(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _check_semantics(job: JobContractRead) -> None:
    closed = job.status is JobStatus.CLOSED
    assert (job.closed_reason is not None) == closed
    assert (job.closed_at is not None) == closed
    if job.is_open:
        assert job.status is JobStatus.OPEN
    assert job.revision >= 1


def test_committed_schema_matches_the_contract_model() -> None:
    generated = JobContractRead.model_json_schema()
    if os.getenv("UPDATE_CONTRACT_FIXTURES") == "1":
        SCHEMA_FILE.write_text(
            json.dumps(generated, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    assert json.loads(SCHEMA_FILE.read_text(encoding="utf-8")) == generated, (
        "Job_Read_Contract drifted from the committed schema. An additive field is "
        "compatible; otherwise publish /internal/v2. Rewrite with UPDATE_CONTRACT_FIXTURES=1."
    )


@pytest.mark.parametrize("index", range(6))
def test_each_example_is_a_valid_contract_job(index: int) -> None:
    examples = _load("job_read_contract.v1.examples.json")
    assert len(examples) == 6
    job = JobContractRead.model_validate(examples[index]["job"])
    _check_semantics(job)
    # Round trip: serializing the parsed example gives the example back.
    assert json.loads(job.model_dump_json()) == examples[index]["job"]


def test_examples_cover_every_documented_case() -> None:
    names = [example["case"] for example in _load("job_read_contract.v1.examples.json")]
    assert names == [
        "open_hl_posted",
        "open_referral_with_salary",
        "paused",
        "closed",
        "closed_expired",
        "past_expiry_still_open",
    ]


def test_page_example_is_a_valid_contract_page() -> None:
    page = Page[JobContractRead].model_validate(_load("job_read_contract.v1.page.example.json"))
    assert page.items
    for job in page.items:
        _check_semantics(job)


def test_batch_example_is_a_valid_contract_batch() -> None:
    batch = JobContractBatchRead.model_validate(_load("job_read_contract.v1.batch.example.json"))
    assert batch.items and batch.not_found
    assert not {job.id for job in batch.items} & set(batch.not_found)


def test_contract_fields_carry_no_referrer_personal_data() -> None:
    fields = set(JobContractRead.model_fields)
    assert not fields & {"full_name", "email", "company_name_of_referrer", "approval_state"}
    assert "posted_by" in fields
