"""Field names that must never appear in any Candidate-facing response schema.

Admin_Internal_Content (candidate-file-and-admin-notes, Requirement 4) and
admin-only metadata. A test walks ``CandidateFileSelf`` and every schema nested in
it and fails on any of these names. ``write_up`` is one-on-one-scheduling's
Outcome_Write_Up field.
"""

ADMIN_INTERNAL_FIELD_NAMES: frozenset[str] = frozenset(
    {
        "notes",
        "note",
        "note_id",
        "tier",
        "note_tier",
        "author_identifier",
        "audit",
        "audit_log",
        "admin_identifier",
        "write_up",
        "one_on_one_write_up",
        "assessment",
        "internal_assessment",
        "rationale",
        "decision",
        "recorded_by_account_id",
        "review_rationale",
        "account_identifier",
        # threads: an author's Account_Identifier is HL-only (4.8).
        "author_account_id",
        "created_by_account_id",
        "actor_id",
        "detail",
        "storage_ref",
        "fulfilled_by",
        "last_error_code",
        "pending_notification_email",
        "downstream_cv_version_ids",
    }
)
