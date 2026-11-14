"""Search: the pure helpers and the request and response shapes (task 12)."""

from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from app.models import Band, CandidateSnapshot
from app.schemas.matching import SearchIn, SearchResultPageOut
from app.services.scorer import EvidenceRef
from app.services.search import (
    SearchExplanation,
    SearchHit,
    SearchPage,
    _lexical_evidence,
    _skill_tokens,
    _websearch,
    query_tokens,
)
from app.services.snapshot import build_candidate
from tests.services.test_snapshot_values import _notes, _profile

NOW = datetime(2026, 11, 13, tzinfo=UTC)


# --- query tokens ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("query", "tokens"),
    [
        ("Which candidates know Kubernetes and live in Haifa?", ["kubernetes", "haifa"]),
        ("strong backend developer for fintech", ["strong", "backend", "developer", "fintech"]),
        ("node.js, C++ and CI/CD", ["node.js", "c++", "ci/cd"]),
        ("מי יודע פייתון בנצרת", ["פייתון", "בנצרת"]),
        ("مين بيعرف بايثون", ["بايثون"]),
        ("Python python PYTHON", ["python"]),
        ("the a of in", []),
        ("", []),
    ],
)
def test_query_tokens_keep_the_meaningful_words(query: str, tokens: list[str]) -> None:
    assert query_tokens(query) == tokens


def test_tokens_are_only_ever_quoted_text_in_the_full_text_query() -> None:
    """5.8: nothing a query contains can become search syntax."""
    tokens = query_tokens('python" OR 1=1 -- ) & !docker <-> | (')

    websearch = _websearch(tokens)

    assert tokens == ["python", "docker"]  # operators and punctuation are not words
    assert websearch == '"python" OR "docker"'
    assert all(part.startswith('"') and part.endswith('"') for part in websearch.split(" OR "))


def test_filter_skills_split_into_vocabulary_tokens_and_other_words() -> None:
    known, other = _skill_tokens(["K8s", "kubernetes", "פייתון", "Salesforce", "salesforce"])

    assert known == ["kubernetes", "python"]
    assert other == ["salesforce"]


# --- evidence --------------------------------------------------------------------


def _snapshot(**facts: Any) -> CandidateSnapshot:
    return CandidateSnapshot(
        record_id="rec-1",
        account_identifier="acc-1",
        lifecycle_state="Approved_Active",
        eligible=True,
        facts_version_id="v1",
        profile={"full_name": "Dana Example", "summary": "Fintech backend developer"},
        facts=facts,
        skills=[],
        search_text="",
        embedding=None,
        notes_fingerprint="none",
        synced_at=NOW,
    )


def test_lexical_evidence_points_at_the_fields_that_hold_the_words() -> None:
    candidate = _snapshot(experience_1="Payments team at a fintech startup", skill_1="Go")

    evidence = _lexical_evidence(candidate, ["fintech", "payments"])

    assert [(ref.kind, ref.key) for ref in evidence] == [
        ("fact", "experience_1"),
        ("profile", "summary"),
    ]
    assert "fintech startup" in evidence[0].snippet


def test_lexical_evidence_is_whole_word_and_never_the_name() -> None:
    candidate = _snapshot(experience_1="Worked on fintechnology")

    assert _lexical_evidence(candidate, ["fintech"]) == [
        EvidenceRef("profile", "summary", "Fintech backend developer")
    ]
    assert _lexical_evidence(candidate, ["dana"]) == []
    assert _lexical_evidence(candidate, []) == []


# --- the snapshot is searchable by canonical tokens (5.5) -------------------------


def test_canonical_skill_and_city_tokens_are_part_of_the_search_text() -> None:
    values = build_candidate(
        _profile(key_skills=["קוברנטיס"], summary="עבדתי עם בايثون", location="חיפה", facts=None),
        _notes(),
    )

    assert "kubernetes" in values.search_text and "haifa" in values.search_text
    assert "קוברנטיס" in values.search_text  # the original wording stays too


# --- shapes ----------------------------------------------------------------------


def test_search_request_defaults_and_bounds() -> None:
    request = SearchIn()

    assert (request.query, request.page, request.page_size) == (None, 1, 25)
    assert request.filters.skills == [] and request.filters.available is None
    assert SearchIn(query="x" * 500).query == "x" * 500


@pytest.mark.parametrize(
    "payload",
    [
        {"query": "x" * 501},
        {"page": 0},
        {"page_size": 0},
        {"page_size": 101},
        {"filters": {"min_years": -1}},
        {"filters": {"skills": [""]}},
        {"filters": {"skills": ["python"] * 21}},
    ],
)
def test_search_request_rejects_out_of_range_input(payload: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        SearchIn.model_validate(payload)


def test_search_response_shape_matches_what_the_frontend_reads() -> None:
    page = SearchPage(
        items=[
            SearchHit(
                record_id="rec-1",
                full_name="Dana Example",
                lifecycle_state="Approved_Active",
                rank_score=0.87,
                explanation=SearchExplanation(
                    matched_filters=["skills: python"],
                    matched_facts=[EvidenceRef("fact", "skill_1", "Python")],
                    job_band=Band.RECOMMENDED,
                ),
            )
        ],
        total=1,
        intent="rank",
        no_match=False,
    )

    payload = SearchResultPageOut.model_validate(page).model_dump(mode="json")

    assert payload == {
        "items": [
            {
                "record_id": "rec-1",
                "full_name": "Dana Example",
                "lifecycle_state": "Approved_Active",
                "rank_score": 0.87,
                "explanation": {
                    "matched_filters": ["skills: python"],
                    "matched_facts": [{"kind": "fact", "key": "skill_1", "snippet": "Python"}],
                    "job_band": "Recommended",
                },
            }
        ],
        "total": 1,
        "intent": "rank",
        "no_match": False,
    }
    empty = SearchResultPageOut.model_validate(SearchPage([], 0, "rank", True)).model_dump()
    assert empty == {"items": [], "total": 0, "intent": "rank", "no_match": True}
