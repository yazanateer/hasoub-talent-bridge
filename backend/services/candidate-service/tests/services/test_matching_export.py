"""MatchingExportService: the pure parts, without a database (matching-and-scoring 1.3).

Covers what the contract promises by construction: no contact field leaves on C1,
unconfirmed records export null facts, the notes query is pinned to
``tier = 'ai_usable'``, the fingerprint and cursor are deterministic.
"""

import dataclasses
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy.dialects.postgresql.base import PGDialect

from app.models.candidate_record import CandidateRecord
from app.models.confirmed_cv_facts import ConfirmedCvFacts
from app.models.enums import LifecycleState
from app.services.errors import ValidationFailed
from app.services.matching_export import (
    AI_USABLE_NOTES_QUERY,
    MAX_PAGE_SIZE,
    NO_NOTES_FINGERPRINT,
    AiUsableNote,
    MatchingExportService,
    build_profile,
    decode_cursor,
    eligible_records_query,
    encode_cursor,
    notes_fingerprint,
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


# --- C1: query shape and cursor ------------------------------------------------


def _sql(query: Any) -> str:
    dialect = PGDialect()  # type: ignore[no-untyped-call]
    return str(query.compile(dialect=dialect, compile_kwargs={"literal_binds": True}))


def test_query_returns_only_current_records_with_one_extra_row() -> None:
    sql = _sql(eligible_records_query(since=None, cursor=None, limit=50))

    assert "candidate_record.is_current IS true" in sql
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


# --- C2: notes -----------------------------------------------------------------


def test_notes_query_is_pinned_to_the_ai_usable_tier() -> None:
    sql = str(AI_USABLE_NOTES_QUERY)

    assert "tier = 'ai_usable'" in sql
    assert ":record_id" in sql
    assert ":tier" not in sql  # the tier is never a parameter (6.1)


class _NoDatabase:
    """Fails loudly if the service touches the session before spec 6 exists."""

    async def execute(self, *args: Any, **kwargs: Any) -> Any:
        raise AssertionError("the notes query must not run before the table exists")


async def test_notes_are_empty_with_fingerprint_none_until_spec_6() -> None:
    record_id = uuid.uuid4()
    service = MatchingExportService(_NoDatabase())  # type: ignore[arg-type]

    notes = await service.ai_usable_notes(record_id=record_id)

    assert notes.record_id == record_id
    assert list(notes.notes) == []
    assert notes.fingerprint == NO_NOTES_FINGERPRINT == "none"


def test_fingerprint_is_none_for_no_notes_and_order_independent() -> None:
    a = AiUsableNote(note_id=uuid.UUID(int=1), text="a", updated_at=NOW)
    b = AiUsableNote(note_id=uuid.UUID(int=2), text="b", updated_at=NOW + timedelta(minutes=1))

    assert notes_fingerprint([]) == "none"
    assert notes_fingerprint([a, b]) == notes_fingerprint([b, a])
    assert len(notes_fingerprint([a, b])) == 64


def test_fingerprint_changes_when_a_note_changes_and_ignores_text() -> None:
    a = AiUsableNote(note_id=uuid.UUID(int=1), text="a", updated_at=NOW)
    edited = dataclasses.replace(a, text="a (edited)", updated_at=NOW + timedelta(seconds=1))
    same_stamp_other_text = dataclasses.replace(a, text="other")

    assert notes_fingerprint([a]) != notes_fingerprint([edited])
    assert notes_fingerprint([a]) == notes_fingerprint([same_stamp_other_text])
