# Implementation Plan

**Status:** approved (2026-11-08)

## Overview

This plan implements the candidate file for Hasoub Talent Bridge (roadmap spec 6)
following `design.md`: the complete admin file view, the restricted Candidate
self-view, two-tier admin notes, the HL_Admin file view audit log, and
candidate data deletion with erasure. The feature is owned end to end by
**`backend/services/candidate-service/`**. **No new microservice is introduced**
and **no AWS resource is provisioned**. The only change outside
`candidate-service` is one small, additive contract in
`backend/services/ai-matching-service/` (`POST /erasure-requests` plus an
`erased_cv_version` tombstone table and its own Alembic revision), which the
design records as decision D1. The UI lives in `frontend/`.

Rules the plan keeps throughout:

- **Human-only isolation is structural.** `AI_Usable` and `Human_Only` notes live
  in two tables with two ORM classes. Modules on the AI side (`app/clients/*`,
  `app/services/ai_notes.py`, `app/api/internal_ai_notes.py`,
  `app/schemas/ai_notes.py`) never import `human_only_note` or `admin_notes`.
  Tasks 5, 8 and the isolation tests (8.10, 8.11) build and verify this.
- **Role-restricted responses are separate Pydantic schemas**, never one schema
  with fields blanked out. The Candidate timeline is a default-deny allow-list.
- **Authorization is a router `require_role` dependency plus a service-layer
  check**, with 401 always evaluated before 403. Audit recording lives in the
  service layer in the same transaction as the read.
- **Erasure is a resumable, idempotent pipeline** (files, one local
  transaction, then the ai-matching-service call). Every state change writes a
  timeline entry with actor and timestamp.
- **Local first.** Everything runs against Docker Compose Postgres, the local
  object store and stubbed or faked peers. No AWS account, S3 bucket, SQS queue
  or Terraform is touched.
- **EN/AR/HE with RTL.** Every user-facing string goes through i18n keys with
  entries in all three locales; layout uses Tailwind logical properties.
- **Cross-service rules.** `candidate-service` reaches `ai-matching-service`
  only through `app/clients/ai_matching.py`; neither reads the other's database;
  no cross-service foreign key exists.

No new runtime dependency is added. Hypothesis is already a dev dependency
(specs 2 and 4) and is the property-based testing library. Each Correctness
Property from the design is implemented by exactly one property test, tagged
`# Feature: candidate-file-and-admin-notes, Property {n}: {property text}`, with
`@settings(max_examples=100)` or more. Pure properties (2 when run on sorted
fixtures, 8, 10, 11 validation half, 18, 22) run without a database; all others
are marked `integration` and skipped when `DATABASE_URL` is unset, following the
existing `requires_db` pattern in `tests/conftest.py`.

Backend task completion (from each affected service directory,
`backend/services/candidate-service/` and `backend/services/ai-matching-service/`):
`uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy .`,
`uv run pytest` all pass. Frontend task completion (from `frontend/`):
`npm run lint && npm run format:check && npm run typecheck && npm run test && npm run build`.
A cross-service change also runs the contract and integration tests below.

## Tasks

- [x] 1. candidate-service: configuration, enums, models and migration
  - [x] 1.1 Add the new settings and document them
    - In `app/core/config.py` add `INTERNAL_AI_NOTES_TOKEN` (no code default;
      absent or empty disables the AI notes contract) and `AUDIT_LOG_PAGE_SIZE`
      read as raw text and resolved by a pure helper
      `resolve_audit_page_size(raw, requested_limit)` that always returns an
      integer in `1..100` (unparseable falls back to `50`, out of range clamps),
      shaped like the existing `resolve_cooling_period`
    - Document both keys in `backend/services/candidate-service/.env.example`
      with non-secret placeholders (`local-dev-ai-notes-token`, `50`); reuse the
      existing `AI_MATCHING_SERVICE_BASE_URL`, `AI_MATCHING_CLIENT_TIMEOUT_SECONDS`
      and `OBJECT_STORE_*` keys; add no AWS key; commit no secret
    - _Requirements: 7.4, 7.5, 10.2, 15.5, 15.6, 15.7_
  - [x] 1.2 Add enums and the new models
    - In `app/models/enums.py` add the `TimelineEventType` members
      `NOTE_CREATED`, `NOTE_EDITED`, `NOTE_DELETED`, `DELETION_REQUESTED`,
      `DELETION_CANCELLED`, `DELETION_ERASING`, `DELETION_COMPLETED`,
      `DELETION_COMPLETED_PENDING_DOWNSTREAM`, and add `NoteTier`, `ViewType`
      and `DeletionStatus`
    - Add `AiUsableNote` (`app/models/ai_usable_note.py`, table
      `admin_note_ai_usable`) and `HumanOnlyNote`
      (`app/models/human_only_note.py`, table `admin_note_human_only`) as two
      unrelated classes with identical columns and no shared base table, each
      with `note_seq` drawn from the shared `admin_note_seq` sequence
    - Add `FileViewAuditEntry` (append-only: `before_update`/`before_delete`
      listeners raise, `seq` identity, `record_id` without a foreign key),
      `DeletionRequest` (partial unique index on open statuses,
      `downstream_cv_version_ids`, `pending_notification_email`/`_locale`,
      `last_error_code`), `ErasureTombstone` (exactly four fields) and
      `DeclinedErasureRetention`
    - Add the nullable `erased_at` column to `CandidateRecord`
    - Add the pure `DELETION_TRANSITIONS` frozenset in `app/services/deletion.py`
      (data only, no FastAPI or DB imports) so later tasks and tests share it
    - _Requirements: 5.7, 8.1, 8.3, 9.8, 12.2, 13.1, 13.16, 14.1, 14.2, 14.4, 15.4_
  - [x] 1.3 Generate and hand-review Alembic revision `0006_candidate_file_tables`
    - Run `uv run alembic revision --autogenerate -m "candidate file tables"` in
      `backend/services/candidate-service/`; hand-review the single additive
      revision: new tables, the `admin_note_seq` sequence, the `erased_at`
      column, the partial unique index, the audit index
      `(record_id, viewed_at DESC, seq DESC)`, and the enum extension via
      `ALTER TYPE ... ADD VALUE` inside `op.get_context().autocommit_block()`
    - No existing column is altered; the change is recorded in candidate-service's
      own migration history only; run `uv run alembic upgrade head`
    - _Requirements: 5.6, 9.8, 12.2, 15.9_
  - [ ]* 1.4 Smoke tests for configuration, structure and migration scope
    - Assert every new `Settings` field has an `.env.example` entry with a
      non-secret placeholder, no AWS key and no secret is committed, no new
      service directory exists, `httpx` is used only under `app/clients/`, and
      candidate-service imports nothing from ai-matching-service
    - _Requirements: 15.1, 15.2, 15.3, 15.4, 15.5, 15.6, 15.7, 15.9_

- [x] 2. candidate-service: storage, outbound client and notifier extensions
  - [x] 2.1 Extend `ObjectStore` and `LocalObjectStore`
    - Add idempotent `delete(ref)` (a missing object is success) and `exists(ref)`
      to the `ObjectStore` protocol and the local implementation
    - _Requirements: 2.7, 13.4, 13.9, 13.10, 15.5_
  - [x] 2.2 Add `AiMatchingClient.erase_artifacts`
    - In `app/clients/ai_matching.py` add `erase_artifacts(ErasureRequest) ->
      ErasureAck` posting `{erasure_id, record_id, cv_version_ids}` to
      `POST /erasure-requests`; reuse the configured base URL and a timeout of at
      most 30 seconds; any non-2xx, timeout or connection failure raises
      `AiMatchingUnavailableError`; the client never leaks its base URL into a
      response; this module must not import `human_only_note` or `admin_notes`
    - _Requirements: 13.5, 13.7, 15.2, 15.3, 15.8_
  - [x] 2.3 Add the erasure-completed notification
    - Add `notify_erasure_completed(contact_email, locale, deletion_request_id)`
      to the `Notifier` protocol and its logging implementation (the log never
      contains the address)
    - Register template `candidate_erasure_completed` in
      `backend/shared/email/templates.py` with English, Arabic and Hebrew text
      that contains no personal data
    - _Requirements: 13.13, 13.14_
  - [x] 2.4* Unit and contract tests for the extended interfaces
    - Test `LocalObjectStore.delete` idempotence and `exists`; test
      `AiMatchingClient.erase_artifacts` against a stubbed peer: request body
      shape, 200 body, repeat idempotence, timeout of at most 30 s honored, error
      status and connection failure raise `AiMatchingUnavailableError`; test the
      notifier template renders in all three locales with no personal data
    - _Requirements: 13.5, 13.7, 13.13, 15.3, 15.8_
  - [x] 2.5 Add shared test fakes and strategies
    - In `tests/fakes/` add a recording `AiMatchingClient`, a recording
      `ObjectStore` with injectable `delete` and `exists` failures, a recording
      `Notifier`, a stub `IdentityClient`, a fixed clock and an
      `httpx.MockTransport` wrapper that captures every outbound request
    - In `tests/strategies.py` add Hypothesis strategies: note bodies in English,
      Arabic, Hebrew and mixed direction with whitespace padding; event types
      including strings outside the enum; fault schedules for storage,
      ai-matching-service and the database; audited request sequences; clocks
      around the cooling boundary
    - _Requirements: 6.8, 6.9, 15.5_

- [x] 3. candidate-service: visibility rule and role-restricted schemas
  - [x] 3.1 Implement the timeline allow-list and the schemas
    - Create `app/services/timeline_visibility.py` with
      `CANDIDATE_VISIBLE_EVENT_TYPES` (default deny: registered, re-registered,
      moved to review, scheduled one-on-one, approved, declined, placed, the CV
      events, `deletion_requested`, `deletion_cancelled`) and
      `candidate_visible(entries)`
    - Create `app/schemas/candidate_file.py` (`CandidateFileAdmin`,
      `CandidateFileSelf`, `CandidateFileCvAdmin` with `file_available`, never a
      `storage_ref`), `admin_note.py`, `ai_notes.py` (exactly `note_id`, `body`,
      `created_at`, `updated_at`), `file_audit.py`, `deletion.py` and
      `visibility.py` with `ADMIN_INTERNAL_FIELD_NAMES`
    - `CandidateFileSelf` is composed only from the existing `*Self` schemas plus
      `TimelineEntrySelf` and `DeletionRequestSelf`; it shares no base class with
      `CandidateFileAdmin`; add `detail` to `TimelineEntryAdmin` and an optional
      `deletion_status` to `ErrorBody`
    - _Requirements: 2.8, 3.1, 3.7, 3.8, 4.1, 4.3, 4.4, 4.5, 4.6, 7.3, 7.6, 10.7, 15.8_
  - [ ]* 3.2 Write property test for Candidate schemas
    - **Property 8: Candidate response schemas cannot carry admin-internal fields**
    - Pure; walks `CandidateFileSelf.model_json_schema()` recursively
    - **Validates: Requirements 4.1, 4.3, 10.7**
  - [ ]* 3.3 Write property test for the timeline allow-list
    - **Property 10: The Candidate timeline is a default-deny allow-list**
    - Pure; includes event type strings outside the enum
    - **Validates: Requirements 4.4, 4.5, 4.6**

- [x] 4. candidate-service: audit log and internal caller authorization
  - [x] 4.1 Implement `FileViewAuditService`
    - Create `app/services/file_audit.py` with `record`, `record_many`, `page`
      and `scrub_cv_references`; `record` only flushes (caller commits), stores
      no profile field or note body, and any failure becomes `AuditUnavailable`
      (503 `audit_unavailable`) after rollback
    - `page` orders by `(viewed_at DESC, seq DESC)`, uses a keyset cursor,
      clamps `limit` through `resolve_audit_page_size`, returns an empty page
      for no entries, writes no audit entry, and treats a record or an
      `erasure_tombstone` as existing (404 otherwise)
    - _Requirements: 9.1, 9.3, 9.4, 9.6, 9.7, 9.8, 10.1, 10.2, 10.3, 10.4, 10.6, 10.8, 14.4, 14.7_
  - [ ]* 4.2 Write property test for audit paging
    - **Property 21: The audit log pages are complete, ordered and bounded**
    - **Validates: Requirements 10.1, 10.2, 10.3, 10.8**
  - [ ]* 4.3 Write property test for page size resolution
    - **Property 22: The configured page size always resolves into 1 to 100**
    - Pure
    - **Validates: Requirements 10.2**
  - [x] 4.4 Add `require_internal_caller`
    - In `app/api/deps.py` accept a request only when `X-Internal-Credential`
      equals `Settings.internal_ai_notes_token` (`hmac.compare_digest`); a
      disabled contract (token unset or empty) accepts nobody; a request carrying
      any `Authorization` bearer is 403; otherwise 401; never call
      identity-service
    - _Requirements: 7.4, 7.5_
  - [ ]* 4.5 Write property test for the internal caller dependency
    - **Property 18: The AI-notes contract accepts only an authenticated internal caller**
    - Pure
    - **Validates: Requirements 7.4, 7.5**

- [x] 5. candidate-service: admin notes and the AI notes contract service
  - [x] 5.1 Implement `AdminNoteService`
    - Create `app/services/admin_notes.py` (the only module besides erasure and
      the migration that imports `HumanOnlyNote`); every method starts with
      `_require_admin`
    - `create` validates the tier (required, one of two) and the trimmed body
      (1 to 5000 characters), reports the offending `field`, locks the record
      (404 if missing or erased), inserts into the table for the tier and appends
      `note_created` with `detail = {note_id, note_tier}` in the same transaction
    - `list_for_record` merges both tiers ordered by `(created_at, note_seq)`;
      `list_unaudited` is the file-composition variant
    - `edit` requires the note to belong to the record, the author to match the
      session, rejects a differing `tier` with a `tier` validation error, never
      writes the tier, and appends `note_edited`; `delete` has the same author
      rule and appends `note_deleted`; a failed timeline append rolls back the
      note change; no method calls an outbound client; no body is logged
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.8, 5.9, 5.10, 5.11, 5.12, 5.14, 6.4, 6.7, 8.1, 8.2, 8.5_
  - [x] 5.2 Implement `AiNotesService`
    - Create `app/services/ai_notes.py` importing `AiUsableNote` only:
      `list_for_record` returns AI-usable notes (empty for an erased or unknown
      record) and `get` raises not-found for any id not in the AI-usable table,
      including human-only ids
    - _Requirements: 6.3, 6.6, 7.1, 7.2, 7.6, 7.7, 7.8, 7.9_
  - [ ]* 5.3 Write property test for note creation validation
    - **Property 11: Note creation validates the tier and the trimmed body and persists exactly what was given**
    - **Validates: Requirements 5.1, 5.2, 5.3, 5.4, 5.5**
  - [ ]* 5.4 Write property test for edit rules
    - **Property 12: Edits replace the body only, never the tier, and only for the author**
    - **Validates: Requirements 5.7, 5.8, 5.9, 5.10**
  - [ ]* 5.5 Write property test for note deletion
    - **Property 13: Deleting a note removes its body from every readable store**
    - **Validates: Requirements 5.11, 7.7**
  - [ ]* 5.6 Write property test for note atomicity
    - **Property 14: Every note mutation is atomic with exactly one body-free timeline entry**
    - **Validates: Requirements 8.1, 8.2, 8.5**
  - [ ]* 5.7 Write property test for the AI notes contract content
    - **Property 17: The AI-notes contract exposes exactly the AI-usable notes and nothing else**
    - Captures executed SQL and asserts `admin_note_human_only` is never named
    - **Validates: Requirements 6.3, 6.6, 7.1, 7.2, 7.6, 7.8**
  - [ ]* 5.8 Write property test for ordering
    - **Property 2: Timeline and notes are ordered chronologically with a stable tie-break**
    - **Validates: Requirements 1.7, 5.6**

- [x] 6. candidate-service: candidate file composition and audited existing reads
  - [x] 6.1 Extend the existing services
    - `CandidateService`: `_current_record`, `get_visible_record`,
      `visible_records` and `list_review_queue` filter `erased_at IS NULL`; add
      the unaudited `load_record_admin`; admin reads become thin wrappers that
      call the loader then `FileViewAuditService.record` (the review queue uses
      `record_many` with `file`); `get_timeline` applies `candidate_visible` for
      non-admins; `register` consults `declined_erasure_retention` and answers
      `cooling_period_active` with the earliest permitted time
    - `CvService`: own-record and admin lookups filter erased records; add
      `view_for_record`; `read_document_admin` and the admin branch of
      `file_access` audit `cv` and `cv_original_file` (with the version id)
    - `TimelineService`: add `scrub_for_erasure` (Core UPDATE; nulls `detail` on
      non-deletion events and replaces the candidate's own `actor_id` with
      `erased`)
    - Any audit failure surfaces as `AuditUnavailable` and withholds the data
    - _Requirements: 1.6, 2.6, 4.4, 9.1, 9.2, 9.3, 9.4, 9.5, 9.7, 9.10, 9.11, 13.16, 14.3_
  - [x] 6.2 Implement `CandidateFileService`
    - Create `app/services/candidate_file.py`: `get_admin_file` runs
      `_require_admin`, opens the transaction at `REPEATABLE READ` (asserting no
      transaction has begun), loads record, timeline, CV view, notes and the
      latest deletion request from one snapshot, checks `ObjectStore.exists` per
      version (error or false becomes `file_available = false`), makes no
      `AiMatchingClient` call, appends exactly one `file` audit entry and commits
    - `get_self_file` derives the record from `session.account_identifier` alone
      (404 when none), builds only from `*Self` schemas, filters the timeline
      through the allow-list and appends no audit entry
    - _Requirements: 1.1, 1.2, 1.3, 1.6, 1.7, 1.8, 2.1, 2.2, 2.3, 2.4, 2.5, 2.7, 2.8, 3.1, 3.2, 3.3, 3.7, 3.8, 9.1, 9.5_
  - [ ]* 6.3 Write property test for file completeness
    - **Property 1: The admin file is complete and independent of the record's owner**
    - **Validates: Requirements 1.1, 1.2, 2.1**
  - [ ]* 6.4 Write property test for the CV section
    - **Property 3: The CV section shows confirmed facts only and never calls the AI service**
    - **Validates: Requirements 2.2, 2.3, 2.4, 2.5**
  - [ ]* 6.5 Write property test for missing files
    - **Property 4: Missing original files degrade gracefully and no internal address is exposed**
    - **Validates: Requirements 2.7, 2.8**
  - [ ]* 6.6 Write property test for the self-view scope
    - **Property 6: The self-view is derived from the session and scoped to the caller's own record**
    - **Validates: Requirements 3.1, 3.3, 3.4, 3.5, 3.6, 11.2**
  - [ ]* 6.7 Write property test for decline message and deletion status in the self-view
    - **Property 7: Self-view shows the decline message and the open deletion status exactly when they apply**
    - **Validates: Requirements 3.7, 3.8**

- [x] 7. candidate-service: deletion request and erasure
  - [x] 7.1 Implement `DeletionService`
    - In `app/services/deletion.py`: `request` (Candidate only, record derived
      from the session, any lifecycle state, lifecycle untouched) locks the
      record, inserts `Requested` and appends `deletion_requested` atomically; a
      concurrent duplicate fails as 409 `deletion_already_open`; `cancel` locks
      the request row and moves `Requested` to `Cancelled` with
      `deletion_cancelled`, otherwise 409 `deletion_not_cancellable` naming the
      status; `list` is HL_Admin only with an optional status filter
    - A failed timeline append rejects the action and leaves the request unchanged
    - _Requirements: 8.3, 8.5, 12.1, 12.2, 12.3, 12.4, 12.5, 12.6, 12.7, 12.8, 12.9, 12.10, 12.11_
  - [x] 7.2 Implement `ErasureService`
    - Create `app/services/erasure.py` with `fulfil` and `retry` as the
      resumable pipeline: (1) start transaction (lock request and record, require
      `Requested` else 409 `deletion_not_fulfillable`, capture contact email,
      locale and `cv_version` ids, set `Erasing`, `fulfilled_by`, append
      `deletion_erasing`); (2) delete each stored file (a failure keeps status
      `Erasing`, keeps references, sets `last_error_code`, returns 502
      `erasure_storage_failed`); (3) one local transaction: delete facts, versions,
      documents and both note tables' rows, scrub the timeline and audit
      `cv_version_id`, copy `account_identifier` and `declined_at` into
      `declined_erasure_retention` when `Declined`, overwrite the record into an
      inert shell with `erased_at` set; (4) `AiMatchingClient.erase_artifacts`;
      (5a) on success `Completed`, tombstone, clear ids and held email, append
      `deletion_completed`, then send the notice best effort; (5b) on failure
      `Completed_Pending_Downstream`, keep ids, append
      `deletion_completed_pending_downstream`, never revert local erasure
    - `retry` re-enters at the first incomplete step: from `Erasing` repeat steps
      2 to 4, from `Completed_Pending_Downstream` repeat only step 4, from
      `Completed` return the current state, otherwise 409
      `deletion_not_retryable`; every step is idempotent; HL_Admin only
    - Purge expired `declined_erasure_retention` rows lazily on fulfil and on
      registration; the two scrub functions are called only from this service
    - _Requirements: 8.3, 13.1, 13.2, 13.3, 13.4, 13.5, 13.6, 13.7, 13.8, 13.9, 13.10, 13.11, 13.12, 13.13, 13.14, 13.15, 13.16, 14.1, 14.2, 14.4, 14.5_
  - [ ]* 7.3 Write property test for the deletion state machine
    - **Property 23: Deletion requests follow the status table, one timeline entry per change**
    - **Validates: Requirements 8.3, 12.1, 12.2, 12.3, 12.4, 12.5, 12.6, 12.10, 12.11, 13.2, 13.12**
  - [ ]* 7.4 Write property test for the admin deletion list
    - **Property 24: The admin deletion list is the filtered set**
    - **Validates: Requirements 12.8**
  - [ ]* 7.5 Write property test for the erasure sweep
    - **Property 25: Erasure removes all personal data and makes the record invisible everywhere**
    - **Validates: Requirements 1.6, 13.4, 13.11, 13.16, 14.5**
  - [ ]* 7.6 Write property test for fault tolerance
    - **Property 26: Erasure is atomic locally, idempotent and resumable under faults**
    - **Validates: Requirements 13.1, 13.5, 13.6, 13.7, 13.8, 13.9, 13.10, 13.15**
  - [ ]* 7.7 Write property test for retained data
    - **Property 27: What survives erasure is minimal and hidden from Candidates**
    - **Validates: Requirements 14.1, 14.2, 14.4, 14.6, 14.7**
  - [ ]* 7.8 Write property test for the cooling period
    - **Property 28: The cooling period still applies after erasure**
    - **Validates: Requirements 14.3**
  - [ ]* 7.9 Write property test for the completion notice
    - **Property 29: The completion notice is best effort and leaves no address behind**
    - **Validates: Requirements 13.13, 13.14**

- [x] 8. candidate-service: routers, wiring and isolation tests
  - [x] 8.1 Implement the admin file router
    - Create `app/api/candidate_file.py` (mounted under `/admin`, every handler
      depends on `require_role(Role.HL_ADMIN)`): `GET /candidates/{record_id}/file`,
      notes `GET`/`POST`/`PUT`/`DELETE`, `GET .../audit-log` (with `limit` and
      `cursor`) and `GET .../erasure-tombstone`; register no `PUT`, `PATCH` or
      `DELETE` on the audit log so FastAPI answers 405; define the service
      providers in this module; handlers stay thin
    - _Requirements: 1.1, 1.3, 1.4, 1.5, 5.1, 5.6, 5.9, 5.11, 5.12, 5.13, 9.8, 9.9, 10.1, 10.5, 11.1, 14.7_
  - [x] 8.2 Implement the deletion router and the self file endpoint
    - Create `app/api/deletion.py`: Candidate `POST /candidates/me/deletion-request`
      and `.../cancel`; HL_Admin `GET /deletion-requests` (`status` filter),
      `POST /deletion-requests/{id}/fulfil` and `.../retry`
    - Add `GET /candidates/me/file` to `app/api/candidates.py` with
      `require_role(Role.CANDIDATE)`; no Candidate-facing endpoint takes a record
      identifier; id-addressed endpoints return 403 to a Candidate before any
      lookup
    - _Requirements: 3.2, 3.4, 3.5, 3.6, 4.9, 12.1, 12.4, 12.6, 12.7, 12.8, 12.9, 13.1, 13.3, 13.8_
  - [x] 8.3 Implement the internal AI notes router
    - Create `app/api/internal_ai_notes.py` (mounted under `/internal`, depends on
      `require_internal_caller`, never on a user role):
      `GET /candidates/{record_id}/ai-notes` and `GET /ai-notes/{note_id}`
      returning the `app/schemas/ai_notes.py` shapes; a human-only id returns the
      same 404 as an unknown id; this module imports only the AI side
    - _Requirements: 6.2, 6.6, 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.8, 7.9_
  - [x] 8.4 Wire routers, errors and the error mapping
    - In `app/main.py` include the three routers; map `AuditUnavailable` to 503
      `audit_unavailable`, identity failures to 503 `dependency_unavailable`, and
      the deletion and erasure errors to the codes in the design's Error
      Handling table; keep the public API proxy segments unchanged and do not
      route `/internal/*` publicly
    - _Requirements: 9.7, 11.5, 11.6, 11.7, 15.8_
  - [ ]* 8.5 Write property test for the authorization matrix
    - **Property 5: Admin-only operations require the HL_Admin role at the router and in the service**
    - **Validates: Requirements 1.4, 1.5, 5.12, 5.13, 5.14, 10.5, 11.1, 11.3, 11.4, 12.9, 13.3**
  - [ ]* 8.6 Write property test for note bodies in Candidate responses
    - **Property 9: A note body never appears in any Candidate response**
    - **Validates: Requirements 4.2, 4.7, 4.8, 4.9**
  - [ ]* 8.7 Write property test for identity failures
    - **Property 30: Identity failures expose no data**
    - **Validates: Requirements 11.6**
  - [ ]* 8.8 Write property test for audit recording
    - **Property 19: The audit log records exactly the expected views**
    - **Validates: Requirements 8.6, 9.1, 9.2, 9.3, 9.4, 9.5, 9.6, 9.10, 9.11, 10.4**
  - [ ]* 8.9 Write property test for audit failure
    - **Property 20: If the audit entry cannot be written, no data is returned**
    - **Validates: Requirements 9.7**
  - [ ]* 8.10 Write the AI isolation tests and property test
    - **Property 15: Human-only bodies never reach an outbound client or an internal endpoint**
    - Add the AST import-wall test (no module under `app/clients/`,
      `app/services/ai_notes.py`, `app/api/internal_ai_notes.py` or
      `app/schemas/ai_notes.py` imports `human_only_note` or `admin_notes`,
      directly or transitively), the SQL-capture test, and the enumeration of
      every `/internal` route and every outbound client class run with a unique
      marker body
    - **Validates: Requirements 6.1, 6.2, 6.7, 6.8, 6.9, 7.9**
  - [ ]* 8.11 Write property test for body leakage into logs and records
    - **Property 16: Human-only bodies never reach a log, metric, timeline, audit entry, notification or error**
    - **Validates: Requirements 6.4**
  - [ ]* 8.12 Write example and structural tests
    - 405 on `PUT`/`PATCH`/`DELETE` of the audit log; self endpoints have no
      record-identifier parameter; original-file route audits `cv_original_file`;
      no search route over note bodies; the two scrub functions have no caller
      outside the erasure service; the suite needs no AWS credentials
    - _Requirements: 2.6, 3.2, 6.5, 9.8, 9.9, 12.7, 15.5, 15.6_

- [x] 9. ai-matching-service: erasure contract
  - [x] 9.1 Add the `ErasedCvVersion` model and Alembic revision `0003`
    - Add `app/models/erased_cv_version.py` (`cv_version_id` PK, `erased_at`) and
      a hand-reviewed additive revision in ai-matching-service's own history; no
      cross-service foreign key
    - _Requirements: 13.5, 15.2, 15.9_
  - [x] 9.2 Implement `POST /erasure-requests` and the tombstone guard
    - In one transaction erase `extracted_field`, `structured_extraction`,
      `raw_extraction` and `parse_job` rows for each id and record each id in
      `erased_cv_version`; return `{erasure_id, erased_cv_version_ids}`; a repeat
      returns 200 and the same body; `record_id` is accepted and ignored for now
    - Refuse a later `POST /parse-jobs` for a recorded id with 409, and make the
      parse worker re-check the tombstone in the transaction in which it writes
      artifacts and drop the job when the id is recorded
    - _Requirements: 13.5, 13.6, 13.9, 15.3_
  - [ ]* 9.3 Contract and unit tests for the erasure endpoint
    - Erases all four artifact kinds, is idempotent, records the tombstone,
      refuses a new parse job for an erased id with 409, and the worker drops a
      job and writes nothing for a recorded id; no AWS
    - _Requirements: 13.5, 13.9, 15.5_

- [x] 10. Checkpoint - backend surfaces complete and locally green
  - Ensure all tests pass with no AWS environment present for
    `candidate-service` and `ai-matching-service`
    (`uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy .`,
    `uv run pytest`), ask the user if questions arise.

- [x] 11. Frontend: candidate file, notes, audit log and deletion UI
  - [x] 11.1 Add i18n keys, types and API hooks
    - Add `file.*`, `notes.*`, `audit.*` and `deletion.*` keys, including
      `file.errors.<code>`, `notes.errors.<code>` and `deletion.errors.<code>`, to
      `en.json`, `ar.json` and `he.json` with parity across the three
    - In `frontend/src/lib/candidateFile/` add `candidateFileApi.ts` declaring
      `CandidateFileAdmin` and `CandidateFileSelf` as unrelated interfaces (so
      Candidate pages cannot reference note or audit fields at compile time),
      plus `useCandidateFile.ts`, `useNotes.ts`, `useAuditLog.ts` and
      `useDeletion.ts` on TanStack Query through the shared axios instance
    - _Requirements: 16.6, 16.8, 17.5, 17.6_
  - [x] 11.2 Build the admin file section components
    - In `frontend/src/components/candidateFile/` add `FileSections` (profile,
      lifecycle, decline message), `FileCvSection` (versions, `CvStatusBadge`,
      confirmed facts, original-file link, localized "unavailable" label when
      `file_available` is false) and `FileTimeline`; render user text in
      `dir="auto"` and wrap inline user text in `<bdi>`; use Tailwind logical
      properties only (`ms-*`, `me-*`, `ps-*`, `pe-*`, `text-start`, `border-s`)
    - _Requirements: 1.1, 2.1, 2.2, 2.7, 16.1, 16.7, 16.8, 16.9_
  - [x] 11.3 Build the notes panel
    - Add `NotesPanel`, `NoteForm` and `NoteTierBadge`; `NoteForm` uses React
      Hook Form and Zod with `tier` as a required radio group with no default
      selected and a Save button disabled until a tier and a trimmed body of 1 to
      5000 characters exist; `NoteTierBadge` shows localized text stating whether
      AI may use the note; edit and delete controls show only on the session
      user's own notes; rejected actions show a localized message
    - _Requirements: 5.1, 5.2, 5.4, 5.10, 16.2, 16.3, 16.6, 16.7, 16.8, 16.9_
  - [x] 11.4 Build the audit log and deletion requests pages
    - Add `AuditLogTable` (cursor-based "load more", fetched only when the audit
      tab opens) and `AdminDeletionRequestsPage` with `DeletionRequestsTable`
      (status filter, Fulfil and Retry actions, localized errors)
    - _Requirements: 10.1, 10.2, 12.8, 13.1, 13.8, 16.4, 16.5, 16.6, 16.8, 16.9_
  - [x] 11.5 Build the Candidate self-view page and deletion request flow
    - Add `CandidateFilePage`, `DeletionRequestCard` and `ConfirmDeletionPanel`:
      an inline confirmation region stating, in localized text, that the request
      asks HasoubLabs to erase the Candidate's data, with a checkbox and explicit
      confirm button; show the status and a Cancel action while `Requested`;
      render no notes panel, audit log or admin control
    - _Requirements: 3.1, 3.7, 3.8, 12.1, 12.4, 17.1, 17.2, 17.3, 17.4, 17.5, 17.6, 17.7_
  - [x] 11.6 Add routes and navigation
    - Add `AdminCandidateFilePage` composing the sections, notes and audit tab;
      register `/admin/candidates/:recordId/file`, `/admin/deletion-requests`
      (`HL_Admin`) and `/candidate/file` (`Candidate`) in `App.tsx`; add a link
      to the file from `AdminCandidateRecordPage`; route guards are UI
      convenience only and the server enforces access
    - _Requirements: 16.1, 16.10, 17.1, 17.8_
  - [ ]* 11.7 Component tests for the admin file and notes
    - Notes panel has no default tier and Save is disabled until valid; tier
      labels in all three locales; unavailable-file label; rejected actions show
      localized messages
    - _Requirements: 2.7, 16.2, 16.3, 16.6_
  - [ ]* 11.8 Component tests for the audit log and deletion requests
    - Audit pagination control; deletion list with Fulfil and Retry; localized
      errors
    - _Requirements: 10.2, 16.4, 16.5, 16.6_
  - [ ]* 11.9 Component tests for the Candidate self-view
    - No notes, audit log or admin control rendered; the confirmation step must
      complete before the request is sent; Cancel shows while `Requested`
    - _Requirements: 17.2, 17.3, 17.4, 17.5_
  - [ ]* 11.10 i18n, bidirectional text and RTL tests
    - Locale key parity for the new keys; mixed English, Arabic and Hebrew note
      text renders inside `dir="auto"` / `<bdi>`; admin and Candidate layouts
      render under `dir="rtl"` for Arabic and Hebrew; no hard-coded display
      string
    - _Requirements: 16.7, 16.8, 16.9, 17.6, 17.7_

- [x] 12. Cross-service integration and full-suite verification (no AWS)
  - [ ]* 12.1 Integration tests with peers stubbed or faked
    - Marked `integration`: admin file end to end with a concurrent writer
      mid-read (snapshot consistency); full erasure flow (request, fulfil, AI
      success, notice); AI down then retry; storage failure then retry;
      registration of an erased declined account inside and after cooling; the
      RBAC matrix (401, 403, 404 for every route across all roles, auth before
      authz, identity down); all using the local object store and stubbed
      peers, skipped when `DATABASE_URL` is unset
    - _Requirements: 1.8, 11.1, 11.6, 13.5, 13.7, 13.8, 13.10, 14.3, 15.5_
  - [ ]* 12.2 Migration test
    - Upgrade and downgrade of `0006` on an empty database and on a database
      holding spec 2 and spec 4 data; the new enum values exist; ai-matching
      `0003` upgrades cleanly
    - _Requirements: 15.9_

- [x] 13. Final checkpoint - full stack green, local providers, no AWS
  - Ensure the backend suites for `candidate-service` and `ai-matching-service`
    and the frontend suite pass with no AWS credentials or resources, and the
    contract and integration tests pass. Ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional (tests) and can be skipped for a faster
  MVP. The invariants they verify should not be skipped for production: human-only
  notes never reach an AI path, Candidates never receive admin content, audit
  failure withholds data, and erasure is atomic locally, idempotent and
  resumable.
- Each task cites the requirements it implements; property sub-tasks also name
  the design property and the requirements it validates. All 30 Correctness
  Properties have exactly one test task: 1 (6.3), 2 (5.8), 3 (6.4), 4 (6.5),
  5 (8.5), 6 (6.6), 7 (6.7), 8 (3.2), 9 (8.6), 10 (3.3), 11 (5.3), 12 (5.4),
  13 (5.5), 14 (5.6), 15 (8.10), 16 (8.11), 17 (5.7), 18 (4.5), 19 (8.8),
  20 (8.9), 21 (4.2), 22 (4.3), 23 (7.3), 24 (7.4), 25 (7.5), 26 (7.6),
  27 (7.7), 28 (7.8), 29 (7.9), 30 (8.7).
- Design decisions D1 to D7 are implemented as written: the ai-matching erasure
  contract (9.1, 9.2), `retry` accepted from `Erasing` (7.2), the inert erased
  shell (1.2, 7.2), audited reads including one `file` entry per queue row (6.1),
  lazy cooling retention purge (7.2), audit `cv_version_id` scrub (4.1, 7.2) and
  the held completion email (7.2). They remain open for confirmation in
  `design.md` and a change there must be reflected here.
- Spec 5 must add the name of its one-on-one write-up field to
  `ADMIN_INTERNAL_FIELD_NAMES`; later specs declare candidate visibility for any
  section they add to the file and add their data to Erasure.
- `design.md` currently has status `draft`; this plan should not be executed
  until the design is approved.
- The scrub functions are the only sanctioned mutations of append-only data and
  are callable only from the erasure transaction.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "9.1"] },
    { "id": 1, "tasks": ["1.2", "2.1", "2.2", "2.3", "9.2"] },
    { "id": 2, "tasks": ["1.3", "2.5", "3.1", "4.4", "9.3"] },
    { "id": 3, "tasks": ["1.4", "2.4", "3.2", "3.3", "4.1", "4.5", "5.1", "5.2", "11.1"] },
    { "id": 4, "tasks": ["4.2", "4.3", "5.3", "5.4", "5.5", "5.6", "5.7", "5.8", "6.1", "11.2", "11.3", "11.4", "11.5"] },
    { "id": 5, "tasks": ["6.2", "7.1", "11.6"] },
    { "id": 6, "tasks": ["6.3", "6.4", "6.5", "6.6", "6.7", "7.2", "7.4", "11.7", "11.8", "11.9", "11.10"] },
    { "id": 7, "tasks": ["7.3", "7.5", "7.6", "7.7", "7.8", "7.9", "8.1", "8.2", "8.3"] },
    { "id": 8, "tasks": ["8.4"] },
    { "id": 9, "tasks": ["8.5", "8.6", "8.7", "8.8", "8.9", "8.10", "8.11", "8.12", "12.1", "12.2"] }
  ]
}
```
