"""Match response shapes: what a Candidate may and may not receive (task 10.2)."""

from datetime import UTC, datetime
from typing import Any

import pytest

from app.models import Band
from app.schemas.matching import (
    ExplanationAdmin,
    ExplanationSelf,
    MatchAdmin,
    MatchSelf,
    NotConfirmedOut,
    is_self_safe,
)
from app.services.matching import (
    JobSummary,
    MatchAdminView,
    MatchSelfView,
    NotConfirmed,
    admin_explanation,
    self_explanation,
)

NOW = datetime(2026, 11, 13, tzinfo=UTC)
FACT = {"kind": "fact", "key": "education", "snippet": "Project in SQL"}
NOTE = {"kind": "note", "key": "note-1", "snippet": "Strong in Kubernetes at the hackathon."}
STORED: dict[str, Any] = {
    "reasons": {"en": "Admin reason.", "ar": "سبب الإدارة.", "he": "נימוק מנהלת."},
    "strengths": [
        {"requirement": "sql", "severity": "required", "evidence": FACT},
        {"requirement": "kubernetes", "severity": "required", "evidence": NOTE},
    ],
    "gaps": [{"requirement": "docker", "severity": "required"}],
    "uncertainties": [],
    "self": {
        "reasons": {"en": "Own reason.", "ar": "السبب.", "he": "הנימוק."},
        "strengths": [{"requirement": "sql", "severity": "required", "evidence": FACT}],
        "gaps": [
            {"requirement": "kubernetes", "severity": "required"},
            {"requirement": "docker", "severity": "required"},
        ],
        "uncertainties": [],
    },
}
COMPONENTS = {"required": 36.67, "nice_to_have": 15.0, "semantic": 2.1, "evidence": 10.0}
JOB = JobSummary("job-1", "Backend Engineer", "Acme (invented)", "Haifa", "hybrid", "Open")


def _self_view(language: str = "en") -> MatchSelfView:
    return MatchSelfView(
        job=JOB,
        score=64,
        band=Band.POSSIBLE_FIT,
        explanation=self_explanation(STORED, language),  # type: ignore[arg-type]
        stale=False,
        computed_at=NOW,
    )


def _admin_view() -> MatchAdminView:
    return MatchAdminView(
        record_id="rec-1",
        full_name="Dana Example",
        lifecycle_state="Approved_Active",
        score=64,
        band=Band.POSSIBLE_FIT,
        explanation=admin_explanation(STORED, COMPONENTS, "en"),
        stale=False,
        computed_at=NOW,
    )


def test_self_shape_has_the_score_the_band_and_the_candidates_own_explanation() -> None:
    payload = MatchSelf.model_validate(_self_view()).model_dump(mode="json")

    assert set(payload) == {"job", "score", "band", "explanation", "stale", "computed_at"}
    assert (payload["score"], payload["band"]) == (64, "Possible_Fit")
    assert payload["job"] == {
        "job_id": "job-1",
        "title": "Backend Engineer",
        "company_name": "Acme (invented)",
        "location": "Haifa",
        "remote": "hybrid",
        "status": "Open",
    }
    assert set(payload["explanation"]) == {"reason", "strengths", "gaps", "uncertainties"}
    assert payload["explanation"]["reason"] == "Own reason."


def test_self_shape_never_carries_a_note_a_breakdown_or_another_identifier() -> None:
    """3.7, 6.3, NFR 1.2: nothing admin-only can be serialised into the self shape."""
    payload = MatchSelf.model_validate(_self_view()).model_dump(mode="json")
    text = str(payload)

    assert is_self_safe(payload)
    assert "hackathon" not in text and "note-1" not in text and "Admin reason" not in text
    assert "components" not in text and "rec-1" not in text and "Dana" not in text
    # The skill only a note shows is a Gap in the candidate's own view.
    assert {"requirement": "kubernetes", "severity": "required"} in payload["explanation"]["gaps"]
    assert not {"components", "record_id", "full_name"} & set(MatchSelf.model_fields)
    assert "components" not in ExplanationSelf.model_fields


def test_admin_shape_carries_the_breakdown_and_the_note_evidence() -> None:
    payload = MatchAdmin.model_validate(_admin_view()).model_dump(mode="json")

    assert payload["record_id"] == "rec-1" and payload["full_name"] == "Dana Example"
    assert payload["explanation"]["components"] == COMPONENTS
    assert payload["explanation"]["strengths"][1]["evidence"] == NOTE
    assert payload["explanation"]["reason"] == "Admin reason."
    assert payload["job"] is None
    assert not is_self_safe(payload)
    assert "components" in ExplanationAdmin.model_fields


@pytest.mark.parametrize(
    ("language", "own", "admin"),
    [
        ("en", "Own reason.", "Admin reason."),
        ("ar", "السبب.", "سبب الإدارة."),
        ("he", "הנימוק.", "נימוק מנהלת."),
    ],
)
def test_the_reason_is_served_in_the_requested_language(
    language: str, own: str, admin: str
) -> None:
    assert self_explanation(STORED, language)["reason"] == own  # type: ignore[arg-type]
    assert admin_explanation(STORED, COMPONENTS, language)["reason"] == admin  # type: ignore[arg-type]


def test_a_missing_language_falls_back_to_english() -> None:
    stored = {"reasons": {"en": "Only English."}, "self": {"reasons": {"en": "Own."}}}

    assert admin_explanation(stored, {}, "he")["reason"] == "Only English."
    assert self_explanation(stored, "ar")["reason"] == "Own."
    assert self_explanation({}, "en") == {
        "reason": "",
        "strengths": [],
        "gaps": [],
        "uncertainties": [],
    }


def test_not_confirmed_shape() -> None:
    assert NotConfirmedOut.model_validate(NotConfirmed()).model_dump() == {
        "status": "cv_not_confirmed"
    }


@pytest.mark.parametrize(
    "payload",
    [
        {"explanation": {"components": {}}},
        {"record_id": "rec-2"},
        {"items": [{"full_name": "Someone Else"}]},
        {"strengths": [{"evidence": {"kind": "note", "key": "n", "snippet": "s"}}]},
        {"rank": 3},
    ],
)
def test_is_self_safe_flags_every_admin_only_field(payload: dict[str, Any]) -> None:
    assert not is_self_safe(payload)
    assert is_self_safe({"score": 64, "explanation": {"strengths": [{"evidence": FACT}]}})
