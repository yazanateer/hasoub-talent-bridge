"""MatchingExportService: the pure parts, without a database (matching-and-scoring 1.3).

Covers what the contract promises by construction: no contact field leaves on C1,
unconfirmed records export null facts, erased and non-current records are never
selected, the cursor is opaque and deterministic, and the module stays on the AI
side of the human-only import wall.
"""

import dataclasses
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.dialects.postgresql.base import PGDialect

from app.models.candidate_record import CandidateRecord
from app.models.confirmed_cv_facts import ConfirmedCvFacts
from app.models.enums import LifecycleState
from app.services import matching_export
from app.services.errors import ValidationFailed
from app.services.matching_export import (
    MAX_PAGE_SIZE,
    build_profile,
    decode_cursor,
    eligible_records_query,
    encode_cursor,
    matching_facts,
)

NOW = datetime(2026, 11, 9, 12, 0, tzinfo=UTC)
EMAIL = "dana@example.com"
PHONE = "+972500000000"


def _record(**overrides: Any) -> CandidateRecord:
    values: dict[str, Any] = {
        "id": uuid.uuid4(),
        "account_identifier": "acc-123",
        "is_current": True,
        "full_name": "Dana",
        "contact_email": EMAIL,
        "phone_number": PHONE,
        "location": "Haifa",
        "years_experience": 2,
        "desired_title": "Backend Engineer",
        "key_skills": ["python", "docker"],
        "preferred_languages": ["ar", "he", "en"],
        "profile_url": "https://example.com/dana",
        "summary": "Junior backend developer.",
        "lifecycle_state": LifecycleState.APPROVED_ACTIVE,
        "created_at": NOW - timedelta(days=3),
        "updated_at": NOW,
    }
    values.update(overrides)
    return CandidateRecord(**values)


def _facts(confirmed_at: datetime, **facts: Any) -> ConfirmedCvFacts:
    return ConfirmedCvFacts(
        id=uuid.uuid4(),
        version_id=uuid.uuid4(),
        facts=facts or {"skill_1": "Kubernetes"},
        confirmed_at=confirmed_at,
    )


# --- C1: build_profile ---------------------------------------------------------


def test_profile_never_carries_contact_fields() -> None:
    profile = build_profile(_record(), _facts(NOW))

    flattened = dataclasses.asdict(profile)
    assert "contact_email" not in flattened["profile"]
    assert "phone_number" not in flattened["profile"]
    assert "profile_url" not in flattened["profile"]
    assert EMAIL not in repr(profile) and PHONE not in repr(profile)


def test_profile_exports_registration_fields_and_lifecycle() -> None:
    record = _record()

    profile = build_profile(record, None)

    assert profile.record_id == record.id
    assert profile.account_identifier == "acc-123"
    assert profile.lifecycle_state is LifecycleState.APPROVED_ACTIVE
    assert profile.profile.full_name == "Dana"
    assert profile.profile.location == "Haifa"
    assert profile.profile.years_experience == 2
    assert profile.profile.desired_title == "Backend Engineer"
    assert profile.profile.key_skills == ["python", "docker"]
    assert profile.profile.preferred_languages == ["ar", "he", "en"]
    assert profile.profile.summary == "Junior backend developer."


def test_unconfirmed_record_exports_null_facts() -> None:
    profile = build_profile(_record(), None)

    assert profile.facts_version_id is None
    assert profile.facts is None
    assert profile.updated_at == NOW


def test_optional_lists_default_to_empty() -> None:
    profile = build_profile(_record(key_skills=None, preferred_languages=None), None)

    assert profile.profile.key_skills == []
    assert profile.profile.preferred_languages == []


def test_confirmed_facts_are_exported_as_confirmed() -> None:
    facts = _facts(NOW - timedelta(hours=1), skill_1="Kubernetes", education="BSc")

    profile = build_profile(_record(), facts)

    assert profile.facts_version_id == facts.version_id
    assert profile.facts == {"skill_1": "Kubernetes", "education": "BSc"}
    assert profile.facts is not facts.facts  # a copy, never the ORM mapping
    assert profile.updated_at == NOW  # profile changed after the confirmation


def test_updated_at_moves_forward_on_a_later_confirmation() -> None:
    later = NOW + timedelta(minutes=5)

    profile = build_profile(_record(), _facts(later))

    assert profile.updated_at == later


def test_contact_details_from_the_cv_are_not_exported_as_facts() -> None:
    """A CV carries its owner's email, phone and links; matching must not get them."""
    facts = _facts(
        NOW,
        full_name="Dana Example",
        email="dana.cv@example.com",
        phone="+972 50 000 0000",
        profile_url="linkedin.com/in/dana",
        skill_1="Python",
        education="BSc Computer Science",
    )

    profile = build_profile(_record(), facts)

    assert profile.facts == {
        "full_name": "Dana Example",
        "skill_1": "Python",
        "education": "BSc Computer Science",
    }
    dumped = repr(profile)
    assert "dana.cv@example.com" not in dumped and "000 0000" not in dumped
    assert "linkedin.com" not in dumped
    # The stored facts are untouched; only the export leaves them out.
    assert facts.facts["email"] == "dana.cv@example.com"


@pytest.mark.parametrize(
    "name",
    [
        "email",
        "Email",
        "e_mail",
        "e-mail",
        "email_address",
        "phone",
        "phone_number",
        "mobile",
        "telephone",
        "whatsapp",
        "address",
        "home_address",
        "profile_url",
        "linkedin",
        "linkedin_url",
        "github",
        "website",
        "contact_details",
    ],
)
def test_any_contact_like_fact_name_is_dropped(name: str) -> None:
    assert matching_facts({name: "x", "skill_1": "Python"}) == {"skill_1": "Python"}


@pytest.mark.parametrize(
    "name",
    ["full_name", "skill_1", "skills", "education", "experience_1", "summary", "languages"],
)
def test_matching_facts_keeps_everything_else(name: str) -> None:
    assert matching_facts({name: "value"}) == {name: "value"}


# --- C1: query shape and cursor ------------------------------------------------


def _sql(query: Any) -> str:
    dialect = PGDialect()  # type: ignore[no-untyped-call]
    return str(query.compile(dialect=dialect, compile_kwargs={"literal_binds": True}))


def test_query_returns_only_current_records_with_one_extra_row() -> None:
    sql = _sql(eligible_records_query(since=None, cursor=None, limit=50))

    assert "candidate_record.is_current IS true" in sql
    assert "candidate_record.erased_at IS NULL" in sql
    assert "ORDER BY candidate_record.updated_at, candidate_record.id" in sql
    assert "LIMIT 51" in sql


def test_since_keeps_profile_changes_and_later_confirmations() -> None:
    sql = _sql(eligible_records_query(since=NOW, cursor=None, limit=10))

    assert "candidate_record.updated_at >=" in sql
    assert "EXISTS" in sql
    assert "confirmed_cv_facts.confirmed_at >=" in sql
    assert "cv_document.record_id = candidate_record.id" in sql


def test_cursor_round_trips_and_resumes_strictly_after_the_row() -> None:
    record_id = uuid.uuid4()
    cursor = encode_cursor(NOW, record_id)

    assert decode_cursor(cursor) == (NOW, record_id)
    sql = _sql(eligible_records_query(since=None, cursor=cursor, limit=10))
    assert "candidate_record.updated_at >" in sql
    assert "candidate_record.id >" in sql


def test_cursor_is_opaque_and_utc() -> None:
    local = datetime(2026, 11, 9, 14, 0, tzinfo=UTC).astimezone()
    cursor = encode_cursor(local, uuid.UUID(int=1))

    assert "|" not in cursor and ":" not in cursor
    decoded_at, _ = decode_cursor(cursor)
    assert decoded_at == datetime(2026, 11, 9, 14, 0, tzinfo=UTC)


@pytest.mark.parametrize("cursor", ["", "not-base64!", "bm90IGEgY3Vyc29y", "MjAyNnx4"])
def test_invalid_cursor_is_a_validation_error(cursor: str) -> None:
    with pytest.raises(ValidationFailed) as excinfo:
        decode_cursor(cursor)
    assert excinfo.value.field == "cursor"


def test_page_size_bound_matches_the_contract() -> None:
    assert MAX_PAGE_SIZE == 200


# --- C2 lives in the AI_Notes_Contract, not here -------------------------------


def test_export_module_never_touches_any_note_table() -> None:
    """Notes reach matching only through candidate-file-and-admin-notes' contract (6.1)."""
    source = Path(matching_export.__file__).read_text()

    assert "human_only" not in source.replace("human-only note model", "")
    assert "admin_note" not in source
    assert "import app.models.human_only_note" not in source
    assert "admin_notes" not in source.replace("admin notes service", "")
