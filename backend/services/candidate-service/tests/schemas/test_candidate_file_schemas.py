from typing import Any

from app.schemas.ai_notes import AiNote
from app.schemas.candidate_file import CandidateFileAdmin, CandidateFileSelf
from app.schemas.visibility import ADMIN_INTERNAL_FIELD_NAMES


def _field_names(node: Any, into: set[str]) -> set[str]:
    if isinstance(node, dict):
        into.update(node.get("properties", {}))
        for value in node.values():
            _field_names(value, into)
    elif isinstance(node, list):
        for value in node:
            _field_names(value, into)
    return into


def test_self_file_schema_has_no_admin_internal_field() -> None:
    names = _field_names(CandidateFileSelf.model_json_schema(), set())
    assert names & ADMIN_INTERNAL_FIELD_NAMES == set()


def test_self_and_admin_files_are_unrelated_types() -> None:
    assert not issubclass(CandidateFileSelf, CandidateFileAdmin)
    assert not issubclass(CandidateFileAdmin, CandidateFileSelf)


def test_admin_file_has_no_storage_reference() -> None:
    assert "storage_ref" not in _field_names(CandidateFileAdmin.model_json_schema(), set())


def test_ai_note_contract_shape_is_exact() -> None:
    assert set(AiNote.model_fields) == {"note_id", "body", "created_at", "updated_at"}
