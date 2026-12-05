"""The Normalization contract, job-service's half (external-job-feed 6.2; Requirements
22.5, 22.6).

``fixtures/job_normalization.v1.*`` are copies of ai-matching-service's
``tests/contracts/job_normalization.v1.*``. Every request example must be a valid
``NormalizeJobRequest`` and every response example a valid ``NormalizedJobRead``,
and both models must cover exactly the fields of the vendored schemas, so a change
on either side that the other has not adopted fails here. ``tests/fakes.py`` builds
the fake Normalization client from the same response examples.
"""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

from app.clients.ai_matching import NormalizedJobRead, NormalizeJobRequest

FIXTURES = Path(__file__).with_name("fixtures")


def _load(name: str) -> Any:
    return json.loads((FIXTURES / f"job_normalization.v1.{name}").read_text(encoding="utf-8"))


def _properties(schema: dict[str, Any], model: type[BaseModel]) -> None:
    assert set(schema["properties"]) == set(model.model_fields), model.__name__
    assert set(schema.get("required", [])) == {
        name for name, field in model.model_fields.items() if field.is_required()
    }, model.__name__


def test_models_cover_the_vendored_schemas() -> None:
    _properties(_load("schema.json"), NormalizedJobRead)
    _properties(_load("request.schema.json"), NormalizeJobRequest)
    field = _load("schema.json")["$defs"]["NormalizedField"]["properties"]
    assert set(field) == {"value", "evidence", "confidence", "warnings"}


@pytest.mark.parametrize("example", _load("request_examples.json"), ids=lambda e: e["name"])
def test_request_examples_round_trip(example: dict[str, Any]) -> None:
    request = NormalizeJobRequest.model_validate(example["request"])
    assert json.loads(request.model_dump_json()) == example["request"]


@pytest.mark.parametrize("example", _load("response_examples.json"), ids=lambda e: e["name"])
def test_response_examples_round_trip(example: dict[str, Any]) -> None:
    response = NormalizedJobRead.model_validate(example["response"])
    assert json.loads(response.model_dump_json()) == example["response"]
