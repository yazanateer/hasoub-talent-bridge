"""The matching ORM models, without a database (matching-and-scoring task 3.1)."""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import CheckConstraint, Table, UniqueConstraint, event

from app import models
from app.core.config import Settings
from app.db.base import Base
from app.models import (
    EMBEDDING_COLUMN_DIMENSION,
    Band,
    CandidateSnapshot,
    CvGuidance,
    JobShortlist,
    JobSnapshot,
    MatchResult,
    MatchTask,
    MatchTaskKind,
    MatchTaskStatus,
    ModelInvocation,
    OverrideLog,
    OverrideLogImmutable,
)
from app.models.shortlist import _reject_mutation

MATCHING_MODELS = (
    CandidateSnapshot,
    JobSnapshot,
    MatchResult,
    CvGuidance,
    JobShortlist,
    OverrideLog,
    MatchTask,
    ModelInvocation,
)


def _table(model: type[Base]) -> Table:
    table = model.__table__
    assert isinstance(table, Table)
    return table


def _unique_sets(model: type[Base]) -> list[tuple[str, ...]]:
    return [
        tuple(column.name for column in constraint.columns)
        for constraint in _table(model).constraints
        if isinstance(constraint, UniqueConstraint)
    ]


def test_every_matching_model_is_registered_and_exported() -> None:
    for model in MATCHING_MODELS:
        assert model.__tablename__ in Base.metadata.tables
        assert model.__name__ in models.__all__


def test_band_values_are_the_prd_labels() -> None:
    assert [band.value for band in Band] == ["Recommended", "Possible_Fit", "Stretch"]


def test_task_enums_cover_the_design() -> None:
    assert {kind.value for kind in MatchTaskKind} == {
        "candidate_changed",
        "job_changed",
        "pair",
        "reconcile",
        "timeline_retry",
        "insights_refresh",
    }
    assert [status.value for status in MatchTaskStatus] == [
        "queued",
        "processing",
        "done",
        "failed",
    ]


def test_snapshot_has_no_contact_or_note_column() -> None:
    """NFR 1.3 and 6.1: nothing in the snapshot can hold an email, phone or note body."""
    columns = set(CandidateSnapshot.__table__.columns.keys())

    assert columns == {
        "record_id",
        "account_identifier",
        "lifecycle_state",
        "eligible",
        "facts_version_id",
        "profile",
        "facts",
        "skills",
        "location_norm",
        "years_experience",
        "search_text",
        "search_tsv",
        "embedding",
        "notes_fingerprint",
        "synced_at",
    }
    assert not {c for c in columns if "email" in c or "phone" in c or "note_body" in c}


def test_snapshot_keys_are_the_owners_opaque_identifiers() -> None:
    assert [c.name for c in CandidateSnapshot.__table__.primary_key] == ["record_id"]
    assert [c.name for c in JobSnapshot.__table__.primary_key] == ["job_id"]
    # No cross-service (or any) foreign key on the matching tables.
    for model in MATCHING_MODELS:
        assert not model.__table__.foreign_keys, model.__tablename__


def test_embedding_columns_share_the_configured_dimension(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy")
    monkeypatch.delenv("EMBEDDING_DIMENSION", raising=False)

    for model in (CandidateSnapshot, JobSnapshot):
        assert getattr(_table(model).c.embedding.type, "dim") == EMBEDDING_COLUMN_DIMENSION  # noqa: B009
    assert Settings().embedding_dimension == EMBEDDING_COLUMN_DIMENSION


def test_search_vector_is_generated_from_search_text() -> None:
    computed = CandidateSnapshot.__table__.c.search_tsv.computed

    assert computed is not None and computed.persisted is True
    assert str(computed.sqltext) == "to_tsvector('simple', search_text)"


def test_match_result_is_one_row_per_pair_with_a_bounded_score() -> None:
    assert ("record_id", "job_id") in _unique_sets(MatchResult)
    checks = [
        str(constraint.sqltext)
        for constraint in _table(MatchResult).constraints
        if isinstance(constraint, CheckConstraint)
    ]
    assert checks == ["score BETWEEN 0 AND 100"]
    for name in ("facts_version_id", "job_version", "notes_fingerprint"):
        assert MatchResult.__table__.c[name].nullable is False  # input identifiers (7.4)


def test_guidance_is_unique_per_candidate_and_job_including_the_general_one() -> None:
    [constraint] = [c for c in _table(CvGuidance).constraints if isinstance(c, UniqueConstraint)]

    assert tuple(column.name for column in constraint.columns) == ("record_id", "job_id")
    assert constraint.dialect_options["postgresql"]["nulls_not_distinct"] is True
    assert CvGuidance.__table__.c.job_id.nullable is True


def test_shortlist_is_unique_per_job_and_candidate() -> None:
    assert ("job_id", "record_id") in _unique_sets(JobShortlist)


def test_pending_tasks_are_unique_per_target_even_with_null_targets() -> None:
    [index] = [i for i in _table(MatchTask).indexes if i.name == "uq_match_task_pending"]

    assert index.unique is True
    assert [column.name for column in index.columns] == ["kind", "record_id", "job_id"]
    options = index.dialect_options["postgresql"]
    assert str(options["where"]) == "status IN ('queued', 'processing')"
    assert options["nulls_not_distinct"] is True


def test_override_log_rejects_update_and_delete() -> None:
    entry = OverrideLog(
        id=uuid.uuid4(),
        job_id="job-1",
        record_id="rec-1",
        actor_account_identifier="acc-admin",
        score=61,
        band=Band.POSSIBLE_FIT,
        created_at=datetime(2026, 11, 11, tzinfo=UTC),
    )

    assert event.contains(OverrideLog, "before_update", _reject_mutation)
    assert event.contains(OverrideLog, "before_delete", _reject_mutation)
    with pytest.raises(OverrideLogImmutable):
        _reject_mutation(None, None, entry)


def test_model_invocation_stores_identifiers_only() -> None:
    """8.4: no column that could hold a name, CV text, note text or query text."""
    assert set(ModelInvocation.__table__.columns.keys()) == {
        "id",
        "purpose",
        "input_ids",
        "duration_ms",
        "outcome",
        "created_at",
    }
