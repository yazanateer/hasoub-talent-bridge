"""Test doubles shared by the External_Job_Feed tests (external-job-feed 6.2).

``FakeNormalizationClient`` answers from the Normalization contract's response
examples (``tests/contract/fixtures/job_normalization.v1.response_examples.json``),
the same files ai-matching-service's own tests produce, so the fake cannot drift
from the real contract unnoticed.
"""

import copy
import json
import uuid
from pathlib import Path
from typing import Any

from app.clients.ai_matching import (
    NormalizationInvalidResponseError,
    NormalizationUnavailableError,
    NormalizedJobRead,
)

_FIXTURES = Path(__file__).resolve().parent / "contract" / "fixtures"


def _examples() -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    requests = json.loads(
        (_FIXTURES / "job_normalization.v1.request_examples.json").read_text(encoding="utf-8")
    )
    responses = json.loads(
        (_FIXTURES / "job_normalization.v1.response_examples.json").read_text(encoding="utf-8")
    )
    by_name = {e["name"]: e["response"] for e in responses}
    by_title = {e["request"]["title"]: by_name[e["name"]] for e in requests}
    return by_name, by_title


EXAMPLE_RESPONSES, RESPONSES_BY_TITLE = _examples()


def field(value: str | None, *, start: int = 0, confidence: float = 0.8) -> dict[str, Any]:
    """One NormalizedField as the contract carries it."""
    if value is None:
        return {"value": None, "evidence": None, "confidence": 0.0, "warnings": []}
    return {
        "value": value,
        "evidence": {"start": start, "end": start + len(value)},
        "confidence": confidence,
        "warnings": [],
    }


def response_for(title: str, **overrides: Any) -> dict[str, Any]:
    """The example response for ``title``, else the ``minimal`` example with the title
    set; ``overrides`` replace whole fields (use ``field``)."""
    base = RESPONSES_BY_TITLE.get(title)
    if base is None:
        base = copy.deepcopy(EXAMPLE_RESPONSES["minimal"])
        base["title"] = field(title)
    response = copy.deepcopy(base)
    response.update(overrides)
    return response


class FakeNormalizationClient:
    """In-memory ``AiMatchingNormalizationClient``.

    ``unavailable`` raises ``NormalizationUnavailableError`` (the AI service is down);
    ``invalid`` raises ``NormalizationInvalidResponseError``. ``overrides`` maps a
    title to a full response. Every call is recorded.
    """

    def __init__(self) -> None:
        self.unavailable = False
        self.invalid = False
        self.overrides: dict[str, dict[str, Any]] = {}
        self.calls: list[dict[str, Any]] = []

    async def normalize(
        self,
        *,
        external_job_version_id: uuid.UUID,
        title: str,
        location_text: str,
        source_content: str,
        language_hint: str | None,
    ) -> NormalizedJobRead:
        self.calls.append(
            {
                "external_job_version_id": external_job_version_id,
                "title": title,
                "location_text": location_text,
                "source_content": source_content,
                "language_hint": language_hint,
            }
        )
        if self.unavailable:
            raise NormalizationUnavailableError("normalization request failed")
        if self.invalid:
            raise NormalizationInvalidResponseError("normalization returned an invalid body")
        return NormalizedJobRead.model_validate(self.overrides.get(title) or response_for(title))

    async def aclose(self) -> None:
        return None
