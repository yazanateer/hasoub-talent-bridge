"""The Normalization contract fixtures, owned by ai-matching-service (external-job-feed
6.1; Requirements 22.3, 22.6).

job-service vendors copies under ``tests/contract/fixtures/job_normalization.v1.*``
and builds its fake Normalization client from the same response examples, so a
change on either side that the other has not adopted fails a test. This test fails
when the committed schema drifts from ``NormalizedJobOut``/``NormalizeJobIn`` or an
example stops validating; run with ``UPDATE_CONTRACT_FIXTURES=1`` to rewrite the
schemas and the response examples (from the deterministic local model) so the
change shows in review.
"""

import json
import os
import uuid
from pathlib import Path
from typing import Any

import pytest

from app.schemas.job_normalization import NormalizedJobOut, NormalizeJobIn
from app.services.job_normalization import normalize_job
from app.services.model_client import StubModelClient

HERE = Path(__file__).parent
RESPONSE_SCHEMA = HERE / "job_normalization.v1.schema.json"
REQUEST_SCHEMA = HERE / "job_normalization.v1.request.schema.json"
REQUESTS = HERE / "job_normalization.v1.request_examples.json"
RESPONSES = HERE / "job_normalization.v1.response_examples.json"
UPDATE = os.getenv("UPDATE_CONTRACT_FIXTURES") == "1"


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


@pytest.mark.parametrize(
    ("path", "model"),
    [(RESPONSE_SCHEMA, NormalizedJobOut), (REQUEST_SCHEMA, NormalizeJobIn)],
)
def test_committed_schema_matches_the_model(path: Path, model: Any) -> None:
    generated = model.model_json_schema()
    if UPDATE:
        _write(path, generated)
    assert _load(path) == generated, (
        "The Normalization contract drifted from the committed schema. An additive field "
        "is compatible; otherwise publish /internal/v2/jobs/normalize. Rewrite with "
        "UPDATE_CONTRACT_FIXTURES=1 and copy the files to job-service."
    )


async def test_response_examples_are_what_the_local_model_returns() -> None:
    requests = _load(REQUESTS)
    produced = []
    for example in requests:
        body = NormalizeJobIn.model_validate(example["request"])
        out = await normalize_job(StubModelClient(), body)
        produced.append({"name": example["name"], "response": out.model_dump(mode="json")})
    if UPDATE:
        _write(RESPONSES, produced)
    assert _load(RESPONSES) == produced


def test_every_example_validates_and_round_trips() -> None:
    requests = {e["name"]: e["request"] for e in _load(REQUESTS)}
    responses = {e["name"]: e["response"] for e in _load(RESPONSES)}
    assert set(requests) == set(responses)
    assert {"english", "arabic", "hebrew", "instruction_like", "minimal"} <= set(requests)
    for name, request in requests.items():
        parsed = NormalizeJobIn.model_validate(request)
        assert json.loads(parsed.model_dump_json()) == request, name
        uuid.UUID(request["external_job_version_id"])
        out = NormalizedJobOut.model_validate(responses[name])
        assert json.loads(out.model_dump_json()) == responses[name], name
