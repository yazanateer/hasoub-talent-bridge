# Implementation Plan

**Status:** approved (2026-10-25)

## Overview

This plan implements candidate CV upload, parsing, review and confirmation
across **two backend services and the frontend**, following the approved design.
The ownership split is strict: `backend/services/candidate-service/` is the
source of truth for CV *metadata* and canonical facts (the `CV_Document`, its
`CV_Version`s, the `Original_File` reference, upload metadata, the authoritative
`Parse_Status` state machine, the confirmation state and the
`Confirmed_CV_Facts`), while `backend/services/ai-matching-service/` owns the
parsing *workflow* and the AI-derived *artifacts* (the `Parse_Job`, the
`Raw_Extraction` including OCR output, and the `Structured_Extraction` whose
`Extracted_Field`s carry confidence and provenance). This feature introduces the
**first domain models, the first service/worker and the first Alembic history in
`ai-matching-service`**. The candidate and admin CV UI lives in `frontend/`.

The two services communicate only through approved contracts: typed REST clients
in the caller's `app/clients/` consuming the peer's published contract, plus an
asynchronous background workflow through the `Background_Queue_Interface`.
Neither service reads or writes the other's database or schema, and no
cross-service foreign key exists; records link across the boundary only by opaque
identifiers (`Account_Identifier` from spec 2 and the opaque `CV_Version` id on
the parse contract). Three AWS-dependent concerns — the
`Object_Storage_Interface`, the `Background_Queue_Interface` and the
`Model_Client_Interface` — are reached through narrow, config-selected
interfaces, each with a local implementation now and a documented cloud
implementation wired in later by `infra-baseline` (spec 12) as a configuration
change only. **This feature provisions no AWS resource and the entire suite runs
locally with both peers stubbed/faked and no AWS account.** No AGPL-licensed
package is introduced; PyMuPDF is explicitly excluded.

Backend language is Python 3.12 (uv); frontend is TypeScript/React (npm), per the
design and steering. Each task builds on the prior ones and ends wired into the
app with no orphaned code. Authoritative `Parse_Status` lives in
`candidate-service` as a data-driven transition table; parse-status transitions
are recorded on the existing spec-2 `Candidate_Timeline` through new nullable
columns so the lifecycle columns are never corrupted; role-restricted responses
are separate Pydantic schemas (self vs admin), never one shape with fields
blanked out; authorization is a router `require_role` dependency plus a
service-layer row-level rule, with 401 always evaluated before 403.

Property-based tests use Hypothesis (`@settings(max_examples=100)`) and each
Correctness Property is implemented by a single property test tagged
`# Feature: cv-upload-and-parsing, Property {n}: {property text}`. Pure properties
(2, 3, 5, 12, 13) run with no database; persistence-spanning properties and
end-to-end flows are marked `integration` and skipped when `DATABASE_URL` is
unset, following each service's existing `requires_db` pattern in
`tests/conftest.py`.

Backend task completion criteria (run from each affected service directory,
i.e. `backend/services/candidate-service/` and
`backend/services/ai-matching-service/`): `uv run ruff check .`,
`uv run ruff format --check .`, `uv run mypy .`, `uv run pytest` all pass.
Frontend task completion (run from `frontend/`):
`npm run lint && npm run format:check && npm run typecheck && npm run test && npm run build`.
A cross-service change additionally runs the contract and integration tests
defined below.

## Tasks

- [x] 1. candidate-service: runtime dependencies and configuration
  - [x] 1.1 Confirm `httpx`, add Hypothesis, and new config keys in candidate-service
    - In `backend/services/candidate-service/pyproject.toml`, confirm `httpx`
      (BSD-3-Clause, already a runtime dependency from spec 2) is present and
      reused for the typed `AiMatchingClient`, and add `hypothesis` (MPL-2.0) to
      the dev/test dependency group; run `uv sync`; introduce no AGPL package and
      do not add PyMuPDF
    - Extend `app/core/config.py` following the existing conventions
      (`BaseSettings`, a local default for every key, `get_settings()`
      `lru_cache`) with `AI_MATCHING_SERVICE_BASE_URL`
      (`http://localhost:8005`), `AI_MATCHING_CLIENT_TIMEOUT_SECONDS` validated
      `≤ 30` (mirroring the spec-2 ≤ 10 identity cap, default `15`),
      `OBJECT_STORE_KIND` (`local`), `OBJECT_STORE_LOCATION` (`./.var/cv-store`),
      `PRESIGNED_URL_TTL_SECONDS` (`300`), and `MAX_CV_FILE_SIZE_BYTES` resolved
      through a raw-text safe-fallback helper shaped like `resolve_cooling_period`
      (absent/non-numeric/non-positive → documented default `10485760`)
    - Ensure no key's absence blocks local startup and that no AWS key exists
    - _Requirements: 2.2, 5.6, 5.8, 11.5_
  - [x] 1.2 Document the new candidate-service keys in `.env.example`
    - Add `AI_MATCHING_SERVICE_BASE_URL`, `AI_MATCHING_CLIENT_TIMEOUT_SECONDS`
      (`15`), `OBJECT_STORE_KIND` (`local`), `OBJECT_STORE_LOCATION`,
      `PRESIGNED_URL_TTL_SECONDS` (`300`) and `MAX_CV_FILE_SIZE_BYTES`
      (`10485760`) with non-secret placeholders in
      `backend/services/candidate-service/.env.example`; commit no secret value
    - _Requirements: 11.5_
  - [ ]* 1.3 Smoke test for candidate-service config/env coverage and the timeout bound
    - Assert every new setting has a matching key in `.env.example`, that
      `AI_MATCHING_CLIENT_TIMEOUT_SECONDS` is `≤ 30`, that the
      `MAX_CV_FILE_SIZE_BYTES` safe-fallback default is a positive bound, and
      that no secret value and no AWS key is committed
    - _Requirements: 2.2, 5.8, 11.5_

- [x] 2. candidate-service: CV enums, models and the additive migration
  - [x] 2.1 Add the `ParseStatus` enum and CV `TimelineEventType` members
    - In `app/models/enums.py` add `ParseStatus` (StrEnum) with exactly the five
      values `Uploaded`, `Parsing`, `Parsed`, `Confirmed`, `Failed`, and add the
      CV `TimelineEventType` members (`CV_UPLOADED`, `CV_REUPLOADED`,
      `CV_PARSING`, `CV_PARSED`, `CV_PARSE_FAILED`, `CV_CONFIRMED`) to the
      existing spec-2 enum
    - _Requirements: 6.1_
  - [x] 2.2 Define the CV models and extend the timeline entry model
    - Add `CvDocument` (`app/models/cv_document.py`) with `id`, `record_id`
      (same-service FK to `candidate_record.id`), nullable `current_version_id`
      and `created_at`; add `CvVersion` (`app/models/cv_version.py`) whose `id`
      is the opaque `cv_version_id` carried on the contract, with `document_id`
      (same-service FK), an opaque `storage_ref` (never an internal address),
      `original_file_name`, `detected_file_type`, `file_size_bytes`,
      `uploaded_at`, `parse_status` (`ParseStatus`), `attempt`, nullable
      `corrections` JSONB and `created_at`; add `ConfirmedCvFacts`
      (`app/models/confirmed_cv_facts.py`) with `id`, `version_id` (same-service
      FK, present only when that version is `Confirmed`), `facts` JSONB and
      `confirmed_at`; extend `CandidateTimelineEntry` with nullable
      `from_parse_status`, `to_parse_status` (`ParseStatus | None`) and `detail`
      (JSONB) columns, leaving the lifecycle `from_state`/`to_state` columns null
      for CV events
    - _Requirements: 1.6, 3.1, 3.2, 6.1, 6.4, 9.1_
  - [x] 2.3 Generate and hand-review the additive Alembic revision
    - Run `uv run alembic revision --autogenerate -m "cv document, version,
      confirmed facts and timeline parse-status columns"` in
      `backend/services/candidate-service/`; hand-review the single additive
      revision (CV tables plus the new nullable timeline columns, no change to
      existing lifecycle columns); run `uv run alembic upgrade head`
    - _Requirements: 1.6, 3.1, 3.2, 6.1_

- [x] 3. candidate-service: parse-status state machine and timeline reuse
  - [x] 3.1 Implement the pure `ParseStatusMachine`
    - Create `app/services/parse_status.py` with a data-driven `PERMITTED`
      `frozenset` of exactly the six transitions (`Uploaded→Parsing`,
      `Parsing→Parsed`, `Parsing→Failed`, `Parsed→Confirmed`, `Failed→Parsing`,
      `Parsed→Parsing`), `can_transition(frm, to)` and `transition(frm, to)`
      raising `ParseTransitionNotPermitted`; pure, with no FastAPI and no DB
      imports; a rejected transition mutates nothing and writes no timeline entry
    - _Requirements: 6.1, 6.2, 6.3_
  - [x] 3.2 Add a timeline helper for CV parse-status transitions
    - Add a thin `candidate-service` helper that appends exactly one
      `CandidateTimelineEntry` for an applied CV event by reusing the spec-2
      `TimelineService.append` (same transaction, next monotonic per-record
      `seq`), populating the new nullable `from_parse_status`/`to_parse_status`
      and `detail` columns and the appropriate CV `TimelineEventType`, and never
      touching the lifecycle columns
    - _Requirements: 6.4, 8.6, 9.6_
  - [ ]* 3.3 Property tests for the state machine and transition logging
    - **Property 5: Only the permitted parse-status transitions are applied; rejections change nothing** (pure, no DB)
    - **Property 6: Every applied parse-status transition appends exactly one timeline entry** (marked `integration`; skipped when `DATABASE_URL` unset)
    - Tag each with `# Feature: cv-upload-and-parsing, Property {n}: ...` and
      `@settings(max_examples=100)`
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 8.6, 9.6_

- [x] 4. candidate-service: Object_Storage_Interface
  - [x] 4.1 Implement the `ObjectStore` protocol and `LocalObjectStore`
    - Create `app/services/object_storage.py` with an `ObjectStore` `Protocol`
      (`put(key, data, content_type) -> ref`, `presigned_url(ref, ttl_seconds)
      -> str`, `open(ref) -> bytes` for internal use) and a `LocalObjectStore`
      storing bytes under `OBJECT_STORE_LOCATION` and minting a signed, expiring
      local URL bounded by `PRESIGNED_URL_TTL_SECONDS`; never return an internal
      object-store address in a value destined for the frontend; select the
      implementation from `OBJECT_STORE_KIND` (the S3 cloud implementation is a
      future config switch and is not implemented here)
    - _Requirements: 1.8, 10.5_
  - [ ]* 4.2 Unit/property tests for TTL and gated serving
    - **Property 18: The Original_File is served only through a time-limited URL granted after the access check** (marked `integration`; skipped when `DATABASE_URL` unset)
    - Assert the minted URL is time-limited to the configured TTL and that no
      internal address is exposed
    - _Requirements: 1.8, 10.5_

- [x] 5. candidate-service: AiMatchingClient (typed outbound client)
  - [x] 5.1 Implement `AiMatchingClient` mirroring `HttpIdentityClient`
    - Create `app/clients/ai_matching.py` with an `AiMatchingClient` protocol and
      an `httpx.AsyncClient`-backed implementation reading
      `AI_MATCHING_SERVICE_BASE_URL` and `AI_MATCHING_CLIENT_TIMEOUT_SECONDS`
      (`≤ 30`) from config; implement `request_parse(req) -> ParseAccepted` and
      `get_structured_extraction(cv_version_id) -> StructuredExtraction`; raise
      `AiMatchingUnavailableError` on timeout, transport error or non-success,
      using fixed error strings that never embed the internal address; mirror the
      spec-2 client exactly
    - _Requirements: 3.5, 5.1, 5.6, 5.8_
  - [ ]* 5.2 Contract tests for `AiMatchingClient` (peer stubbed)
    - Verify against `ai-matching-service`'s published parse contract with a stub
      fixture plus fault fixtures (timeout, error status, connection failure):
      the parse-request shape and accepted response, that the configured timeout
      `≤ 30 s` is honored and a slow response raises `AiMatchingUnavailableError`,
      that the extraction fetch returns fields with confidence and provenance,
      and that the internal address never appears in a returned value; no real
      peer and no AWS required
    - _Requirements: 3.5, 5.1, 5.6, 5.8_

- [x] 6. candidate-service: CV schemas (self vs admin vs internal)
  - [x] 6.1 Implement the role-restricted CV schemas
    - In `app/schemas/cv.py` add distinct Pydantic shapes — `CvVersionSelf` /
      `CvVersionAdmin`, `CvDocumentSelf` / `CvDocumentAdmin`,
      `StructuredExtractionSelf` (fields with value, `Field_Confidence` and
      `Field_Provenance` for review), `FileAccessSelf` / `FileAccessAdmin` (a
      time-limited URL, never an internal address), `ConfirmIn` (confirmed values
      plus optional corrections) and `ParseStatusCallbackIn` (internal callback
      body) — never one shape with fields blanked out
    - _Requirements: 3.6, 7.1, 10.5, 10.6_

- [x] 7. candidate-service: CvService business logic
  - [x] 7.1 Implement upload, validation and the parse request in `CvService`
    - Create `app/services/cv.py` (`CvService`, no FastAPI imports); implement
      `upload(session, file)`: enforce the role and own-record checks and
      PDF/DOCX type, size `≤ Maximum_File_Size` and non-zero-byte validation
      (storing nothing and leaving existing CV data unchanged on rejection);
      store the `Original_File` through the `Object_Storage_Interface`; create a
      `CvDocument` on first upload or a new current `CvVersion` on re-upload while
      preserving every prior version, its file, metadata and facts; persist the
      `CvVersion` (and `CvDocument` on first upload) atomically with exactly one
      timeline entry; mint the presigned-style file URL and call
      `AiMatchingClient.request_parse(...)`, transitioning `Uploaded→Parsing` on
      acceptance; on `AiMatchingUnavailableError` set `Parse_Status` to `Failed`
      preserving the `Original_File` and upload metadata
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 2.1, 2.3, 2.4, 2.5, 2.6, 5.1, 5.6, 9.1, 9.2_
  - [x] 7.2 Implement status application, review, correction, confirm and retry
    - Add `apply_reported_status(version_id, attempt, status)` applying the
      reported status idempotently through the `ParseStatusMachine` (a repeated
      `(CV_Version, Parse_Status)` is a no-op); `read_document(session)`;
      `read_extraction(session, version_id)` returning the
      `Structured_Extraction` only while `Parsed` via the typed client;
      `submit_corrections(...)` retaining corrections while `Parsed`;
      `confirm(session, version_id, corrections)` allowed only from `Parsed` by
      the owner, persisting `ConfirmedCvFacts` (including corrections) and the
      `Parsed→Confirmed` transition atomically with exactly one timeline entry
      (conflict naming the current status otherwise; forbidden for a non-owner,
      leaving status and facts unchanged); and `retry(session, version_id)`
      transitioning `Failed→Parsing` with a new `attempt` and a fresh parse
      request
    - _Requirements: 3.4, 6.6, 6.7, 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 7.8, 8.1, 8.2, 8.3, 8.5_
  - [x] 7.3 Implement current-facts resolution, row-level ownership and file access
    - Add `current_confirmed_facts(document)` returning the most recent
      previously `Confirmed` version's facts while a newer current version has
      not yet reached `Confirmed`, and the current version's facts once it reaches
      `Confirmed` (superseding prior); add `visible_cv(session, query)` applying
      the service-layer row-level rule (a `Candidate` sees only its own record's
      CV data; an `HL_Admin` sees any) independently of any router check; add
      `file_access(session, record_id, version_id)` that mints a time-limited URL
      only after the ownership/admin gate passes and refuses otherwise
    - _Requirements: 3.2, 6.5, 9.3, 9.4, 9.5, 10.1, 10.2, 10.3, 10.4, 10.5, 10.8_
  - [ ]* 7.4 Property tests for CvService invariants (mixed)
    - **Property 2: File validation accepts only PDF/DOCX within the size bound and otherwise mutates nothing** (pure, no DB)
    - **Property 3: Maximum file size resolves to a positive bound with a safe default** (pure, no DB)
    - **Property 1: Upload by the owning Candidate creates one current version with an atomic timeline entry** (`integration`)
    - **Property 4: Exactly one current version per document across all histories** (`integration`)
    - **Property 7: Confirmed is the only status under which a version has (and makes eligible) its facts** (`integration`)
    - **Property 9: Confirmation persists confirmed facts (with corrections) atomically and only from Parsed by the owner** (`integration`)
    - **Property 10: Confirmed facts are never created or altered without an explicit confirmation** (`integration`)
    - **Property 11: The record's current CV-derived facts follow the most recent Confirmed version** (`integration`)
    - **Property 16: Parse unavailability or a corrupt file yields Failed while preserving the original file** (`integration`)
    - **Property 17: Access to any CV data is owner-only for Candidates and unrestricted for HL_Admin, server-side** (`integration`)
    - Tag each with `# Feature: cv-upload-and-parsing, Property {n}: ...` and
      `@settings(max_examples=100)`; `integration` tests skip when `DATABASE_URL`
      is unset
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.6, 1.7, 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 3.2, 3.4, 6.6, 6.7, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 7.8, 8.1, 8.2, 8.3, 8.5, 9.1, 9.2, 9.4, 9.5, 10.1, 10.2, 10.3, 10.4_

- [x] 8. candidate-service: routers and wiring (self, admin, internal)
  - [x] 8.1 Implement the candidate self CV router
    - Create `app/api/cv.py` with thin handlers for upload/re-upload
      (`require_role(Candidate)`), read own document + versions + status, read the
      extraction while `Parsed`, submit corrections, confirm, retry a `Failed`
      version, and obtain a time-limited `Original_File` URL (each via
      `get_current_session` plus the service row-level rule), returning the self
      schemas and the shared error envelope with distinct 401/403/409/422
      statuses; include the router in `app/api/router.py`
    - _Requirements: 1.1, 1.5, 7.1, 7.3, 7.5, 7.6, 8.3, 10.5, 10.7_
  - [x] 8.2 Implement the admin and internal routers
    - Create `app/api/admin_cv.py` with handlers gated by
      `require_role(HL_Admin)` returning the admin schemas for any candidate's CV
      document/versions and file access regardless of owner; create
      `app/api/internal_parse.py` exposing the idempotent, service-to-service
      status-callback endpoint (`POST /internal/cv-versions/{id}/parse-status`)
      addressed by the `callback_url`, delegating to
      `CvService.apply_reported_status`; include both in `app/api/router.py`
    - _Requirements: 3.6, 5.5, 5.8, 10.4, 10.6, 10.8_
  - [ ]* 8.3 Integration tests for the candidate-service endpoint flows and RBAC matrix
    - End-to-end via `httpx.AsyncClient` with `AiMatchingClient` and the
      `Object_Storage_Interface` stubbed/faked: upload → `Parsing` → status
      callback `Parsed` → review → confirm → `Confirmed`; upload → parse
      unavailable → `Failed` → retry → `Parsing`; re-upload preserving prior
      versions and current-facts resolution; plus the full 401/403/404/409/422
      RBAC matrix across self, admin and internal endpoints including
      authentication-before-authorization ordering and the `file` endpoint
      refusing before the ownership/admin check passes; marked `integration`,
      skipped when `DATABASE_URL` is unset
    - _Requirements: 1.3, 1.4, 1.5, 3.6, 5.5, 6.5, 7.5, 7.6, 10.1, 10.3, 10.4, 10.7, 10.8_

- [x] 9. Checkpoint - candidate-service CV surface complete and locally green
  - Ensure all tests pass with no AWS environment present, ask the user if
    questions arise.

- [x] 10. ai-matching-service: runtime dependencies and configuration
  - [x] 10.1 Add parsing/runtime dependencies and new config keys
    - In `backend/services/ai-matching-service/pyproject.toml` add the runtime
      dependencies `httpx` (BSD-3-Clause, for the status-callback client),
      `pypdfium2` (BSD-3-Clause/Apache-2.0, PDF text), `python-docx` (MIT, DOCX
      text) and `pytesseract` (Apache-2.0, OCR binding — note the system
      `tesseract` binary with `heb` and `ara` language packs is required), and
      `hypothesis` (MPL-2.0) to the dev/test group; run `uv sync`; introduce no
      AGPL package and do not add PyMuPDF
    - Extend `app/core/config.py` (the first non-trivial settings for this
      service) following the same `BaseSettings`/default/`lru_cache` conventions
      with `CANDIDATE_SERVICE_BASE_URL` (`http://localhost:8002`),
      `CANDIDATE_CLIENT_TIMEOUT_SECONDS` (`15`), `QUEUE_KIND` (`local`),
      `MODEL_CLIENT_KIND` (`stub`) and `OCR_SUFFICIENCY_THRESHOLD` resolved
      through a raw-text safe-fallback helper (absent/non-numeric/non-positive →
      safe default `40`)
    - _Requirements: 4.2, 4.6, 5.7, 11.1, 11.5_
  - [x] 10.2 Document the new ai-matching-service keys in `.env.example`
    - Add `CANDIDATE_SERVICE_BASE_URL`, `CANDIDATE_CLIENT_TIMEOUT_SECONDS` (`15`),
      `QUEUE_KIND` (`local`), `MODEL_CLIENT_KIND` (`stub`) and
      `OCR_SUFFICIENCY_THRESHOLD` (`40`) with non-secret placeholders in
      `backend/services/ai-matching-service/.env.example`; commit no secret value
      and no AWS key
    - _Requirements: 11.5_

- [x] 11. ai-matching-service: domain models and the first Alembic history
  - [x] 11.1 Define the parsing-artifact models
    - Add `ParseJob` (`app/models/parse_job.py`) with `id`, opaque
      `cv_version_id` (no cross-service FK), `attempt`, internal `status`,
      `created_at` and `UniqueConstraint("cv_version_id", "attempt")` as the
      idempotency key; `RawExtraction` (`app/models/raw_extraction.py`) with
      opaque `cv_version_id` (unique), `text`, `used_ocr` and `created_at`;
      `StructuredExtraction` (`app/models/structured_extraction.py`) with opaque
      `cv_version_id` (unique) and `created_at`; and `ExtractedField` with
      `extraction_id` (same-service FK), `name`, `value`, `confidence`,
      `provenance_start` and `provenance_end`; these are parsing artifacts, never
      canonical candidate data
    - _Requirements: 3.3, 4.4, 4.7, 5.4, 8.4_
  - [x] 11.2 Generate the first Alembic revision for ai-matching-service
    - Run `uv run alembic revision --autogenerate -m "parse job and extraction
      artifacts"` in `backend/services/ai-matching-service/`; hand-review the
      single revision (including the idempotency unique constraint and the
      per-`cv_version_id` unique constraints); run `uv run alembic upgrade head`
    - _Requirements: 5.4, 8.4_

- [x] 12. ai-matching-service: queue and model-client interfaces
  - [x] 12.1 Implement the `Background_Queue_Interface`
    - Create `app/services/queue.py` with a `JobQueue` `Protocol` and a
      `LocalQueue` in-process/container implementation selected by `QUEUE_KIND`;
      the SQS cloud implementation is a future config switch and is not
      implemented here
    - _Requirements: 5.7, 11.1_
  - [x] 12.2 Implement the `Model_Client_Interface` and grounding contract
    - Create `app/services/model_client.py` with a `ModelClient` `Protocol`
      (`extract(raw_text) -> list[ExtractedFieldDraft]`, each draft carrying a
      provenance span) and a deterministic `StubModelClient` selected by
      `MODEL_CLIENT_KIND`; the interface contract requires grounding so that only
      fields whose provenance span is a valid, present span of the
      `Raw_Extraction` are admitted and no field value is fabricated; the Bedrock
      cloud implementation is a future config switch and is not implemented here
    - _Requirements: 4.4, 4.5, 4.6_

- [x] 13. ai-matching-service: text extraction and the parse workflow
  - [x] 13.1 Implement multilingual text extraction with OCR fallback
    - Create a text-extraction module that extracts text from PDF (pypdfium2) and
      DOCX (python-docx), applies `OCR_Fallback` (Tesseract with `heb`+`ara`
      packs) when direct extraction is below `OCR_SUFFICIENCY_THRESHOLD`, and
      preserves English, Arabic and Hebrew text in the produced `Raw_Extraction`
    - _Requirements: 4.1, 4.2, 4.3_
  - [x] 13.2 Implement `ParseJobService`
    - Create `app/services/parsing.py` (`ParseJobService`, no FastAPI imports):
      create or look up a `Parse_Job` idempotently keyed by
      `(cv_version_id, attempt)`, enqueue it through the
      `Background_Queue_Interface`, and expose the completed
      `Structured_Extraction`; it never writes canonical candidate data
    - _Requirements: 5.2, 5.4_
  - [x] 13.3 Implement the status-callback client
    - Create `app/clients/candidate.py` with a `StatusCallbackClient` mirroring
      the spec-2 `HttpIdentityClient`: configured `CANDIDATE_SERVICE_BASE_URL` +
      `CANDIDATE_CLIENT_TIMEOUT_SECONDS`, `report_status(cv_version_id, attempt,
      parse_status)` against the internal callback endpoint, fixed error strings
      that never leak the internal address, retried on transient failure
    - _Requirements: 5.5_
  - [x] 13.4 Implement the parse worker owning the workflow
    - Create `app/worker/parse_worker.py` (and `app/worker/__init__.py`) that
      dequeues a `Parse_Job`, fetches the `Original_File` through the
      presigned-style URL, produces the `Raw_Extraction` (direct extraction with
      OCR fallback below threshold), obtains a grounded `Structured_Extraction`
      through the `Model_Client_Interface` admitting only provenance-valid
      fields, persists the artifacts idempotently (no duplicate
      `Raw_Extraction`/`Structured_Extraction`), and reports the terminal
      `Parse_Status` (`Parsed` or `Failed`, including on a corrupt/unreadable
      file) through the `StatusCallbackClient`; the worker belongs to this
      service and introduces no sixth microservice
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 5.3, 5.4, 8.1, 8.4_

- [x] 14. ai-matching-service: parse router and wiring
  - [x] 14.1 Implement the parse contract router
    - Create `app/api/parse.py` with `POST /parse-jobs` (returns `202 Accepted`
      with the initial status, idempotent via `ParseJobService`) and
      `GET /cv-versions/{cv_version_id}/extraction` returning the
      `Structured_Extraction`; add the `ParseRequestIn`, `ParseAcceptedOut` and
      `StructuredExtractionOut` schemas; include the router in the service's
      `app/api/router.py`
    - _Requirements: 5.1, 5.2, 5.5_
  - [ ]* 14.2 Property, integration and contract tests for the parsing pipeline
    - **Property 12: Extraction is grounded — every structured field is traceable to the raw text** (pure, no DB)
    - **Property 13: Raw extraction is produced, preserves multilingual text, and uses OCR fallback below threshold** (pure, no DB)
    - **Property 14: Parse processing is idempotent per CV version** (`integration`)
    - **Property 15: A new Uploaded version triggers exactly one accepted, enqueued parse request, and status flows back** (`integration`)
    - Add integration tests for parse-request accepted → enqueue → worker
      produces `Raw_Extraction` (direct and OCR-fallback paths) and a grounded
      `Structured_Extraction` → idempotent reprocessing produces no duplicates;
      add a contract test for `StatusCallbackClient` confirming the callback body
      shape and that a repeated `(CV_Version, Parse_Status)` callback is tolerated
      idempotently; tag each property with
      `# Feature: cv-upload-and-parsing, Property {n}: ...` and
      `@settings(max_examples=100)`; `integration` tests skip when `DATABASE_URL`
      is unset
    - _Requirements: 4.4, 4.5, 4.1, 4.2, 4.3, 5.1, 5.2, 5.4, 5.5, 8.3, 8.4_

- [x] 15. Checkpoint - ai-matching-service parsing workflow complete and locally green
  - Ensure all tests pass with no AWS environment present, ask the user if
    questions arise.

- [x] 16. Frontend: API hooks and the CV upload/status/review UI
  - [x] 16.1 Add CV query/mutation hooks through the shared axios instance
    - Add `useCvDocument`, `useUploadCv`, `useCvExtraction`, `useSubmitCvCorrections`,
      `useConfirmCv`, `useRetryCvParse` and `useCvFileAccess` TanStack Query hooks
      next to the CV feature, calling through the single axios instance in
      `frontend/src/lib/api.ts` (single public API origin, no internal address)
    - _Requirements: 12.1, 12.8_
  - [x] 16.2 Implement the upload, status, review/correct/confirm and retry views
    - Add the CV page/components under `frontend/src/pages/` and
      `frontend/src/components/`: an upload control that submits to the single API
      origin and shows a localized type/size validation message on rejection; a
      `Parse_Status` display reflecting all five states (`Uploaded`, `Parsing`,
      `Parsed`, `Confirmed`, `Failed`); a review view presenting each
      `Extracted_Field` with its `Field_Confidence` and `Field_Provenance`,
      allowing corrections and an explicit confirm action while `Parsed`; and a
      `Failed` state showing a localized message with a retry action; add every
      user-facing string as i18n keys to `en.json`, `ar.json` and `he.json` (no
      hard-coded strings) and verify RTL under `dir="rtl"`; wire routes in
      `frontend/src/App.tsx` behind a `Candidate` route guard, relying on
      server-side authorization as the boundary
    - _Requirements: 12.1, 12.2, 12.3, 12.4, 12.5, 12.6, 12.7, 12.8_
  - [ ]* 16.3 Component tests for the CV UI
    - Vitest + Testing Library: upload submits to the single API origin; the
      localized type/size validation message; the `Parse_Status` display across
      all five states; the review/correct/confirm view (fields with confidence +
      provenance, explicit confirm); the `Failed` state (localized message +
      retry); assert strings resolve from all three locale files, render under
      RTL, and that the frontend performs no authoritative access gate
    - _Requirements: 12.1, 12.2, 12.3, 12.4, 12.5, 12.6, 12.7, 12.8_

- [x] 17. Cross-service integration and full-suite verification (no AWS)
  - [x] 17.1 Wire and verify the end-to-end local flow with both peers stubbed/faked
    - Add marked `integration` tests exercising the full local flow across the
      config-selected local interfaces: upload → `Parsing` → status callback
      `Parsed` → review → confirm → `Confirmed`; parse unavailable → `Failed` →
      retry → `Parsing`; and re-upload/versioning with current-facts resolution;
      confirm the whole suite (unit, property, integration, contract, frontend,
      smoke) runs and passes with no AWS credentials or environment, using the
      local `Object_Storage_Interface`, `Background_Queue_Interface` and
      `Model_Client_Interface` and both peers stubbed/faked, provisioning and
      contacting no AWS resource; `integration` tests skip when `DATABASE_URL` is
      unset
    - _Requirements: 11.2, 11.3, 11.4, 11.6_

- [x] 18. Final checkpoint - full stack green, local providers, no AWS
  - Ensure the backend suites for `candidate-service` and `ai-matching-service`
    (`uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy .`,
    `uv run pytest`) and the frontend suite (`npm run lint && npm run
    format:check && npm run typecheck && npm run test && npm run build`) all pass
    with no AWS environment present, and that the cross-service contract and
    integration tests pass. Ask the user if questions arise.
  - _Requirements: 11.2, 11.3, 11.6_

## Notes

- Tasks marked with `*` are optional (tests) and can be skipped for a faster
  MVP, but the invariants (PDF/DOCX-and-size validation that mutates nothing on
  rejection, the six-transition parse-status machine with one timeline entry per
  applied transition and none on a rejected one, `Confirmed` as the only status
  with eligible facts, no facts without explicit confirmation, current-facts
  following the most recent `Confirmed` version, grounded extraction with no
  fabricated fields, per-`CV_Version` idempotency, `Failed`-with-preserved-file
  recovery, owner-only server-side access, the time-limited gated file URL, and
  the no-AWS constraint) are validated by these property, integration and
  contract tests and should not be skipped for production.
- Each task references the specific acceptance criteria it implements for
  traceability; property sub-tasks additionally name the design property and the
  requirements it validates.
- Pure properties (2, 3, 5, 12, 13) run without a database; persistence-spanning
  properties (1, 4, 6, 7, 8, 9, 10, 11, 14, 15, 16, 17, 18) and end-to-end flows
  are marked `integration` and skipped when `DATABASE_URL` is unset, per each
  service's existing `requires_db` pattern in `tests/conftest.py`.
- No cross-service foreign key exists; records link across the boundary only by
  the opaque `cv_version_id` (and `Account_Identifier` from spec 2). Neither
  service reads or writes the other's database or schema; `candidate-service`
  reaches parsing artifacts only through `app/clients/ai_matching.py` and
  `ai-matching-service` reports status only through `app/clients/candidate.py`.
- The parsing worker belongs to `ai-matching-service/app/worker/`; no sixth
  microservice is introduced. Object storage, the queue and the model are reached
  only through their config-selected interfaces; the S3, SQS and Bedrock cloud
  implementations are future config switches owned by `infra-baseline` (spec 12)
  and are not implemented here. No AGPL package is added and PyMuPDF is excluded.
- Every CV state change — upload, each `Parse_Status` transition, confirmation,
  and each new `CV_Version` — is recorded on the existing `Candidate_Timeline`
  with the acting actor and a timestamp through the new nullable parse-status
  columns, without corrupting the spec-2 lifecycle columns.

## Task Dependency Graph

```mermaid
graph TD
    T1["1. candidate-service: deps + config"] --> T2["2. CV enums, models, migration"]
    T2 --> T3["3. ParseStatusMachine + timeline reuse"]
    T1 --> T4["4. Object_Storage_Interface"]
    T1 --> T5["5. AiMatchingClient"]
    T2 --> T6["6. CV schemas (self/admin/internal)"]
    T3 --> T7["7. CvService business logic"]
    T4 --> T7
    T5 --> T7
    T6 --> T7
    T7 --> T8["8. Routers + wiring"]
    T8 --> T9["9. Checkpoint: candidate-service"]

    T9 --> T10["10. ai-matching-service: deps + config"]
    T10 --> T11["11. Models + first Alembic history"]
    T10 --> T12["12. Queue + model-client interfaces"]
    T11 --> T13["13. Extraction + parse workflow"]
    T12 --> T13
    T13 --> T14["14. Parse router + wiring"]
    T14 --> T15["15. Checkpoint: ai-matching-service"]

    T15 --> T16["16. Frontend: hooks + CV UI"]
    T16 --> T17["17. Cross-service integration (no AWS)"]
    T17 --> T18["18. Final checkpoint: full stack"]
```

```json
{
  "waves": [
    { "id": 0, "tasks": ["1"] },
    { "id": 1, "tasks": ["2", "4", "5"] },
    { "id": 2, "tasks": ["3", "6"] },
    { "id": 3, "tasks": ["7"] },
    { "id": 4, "tasks": ["8"] },
    { "id": 5, "tasks": ["9"] },
    { "id": 6, "tasks": ["10"] },
    { "id": 7, "tasks": ["11", "12"] },
    { "id": 8, "tasks": ["13"] },
    { "id": 9, "tasks": ["14"] },
    { "id": 10, "tasks": ["15"] },
    { "id": 11, "tasks": ["16"] },
    { "id": 12, "tasks": ["17"] },
    { "id": 13, "tasks": ["18"] }
  ]
}
```
