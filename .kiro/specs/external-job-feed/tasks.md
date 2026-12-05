# Implementation Plan: External Job Feed

**Status:** approved (2026-12-05)

## Overview

The feature is built inside `job-service`, which owns every new table, the
adapters, the ingestion pipeline, the review queue and the Job created on
approval. `ai-matching-service` gains one thing: the Normalization endpoint, its
schema and `ModelClient.extract_job`. There is no new microservice, no AWS
resource, no scheduler and no change to the Job_Read_Contract. Languages are
fixed by the design: Python 3.12 (FastAPI, SQLAlchemy 2 async, Alembic, pytest,
Hypothesis) for the backend and TypeScript (React 19, TanStack Query, RHF + Zod,
react-i18next, Vitest) for the frontend.

Order: persistence, settings and schemas, adapter interface and safe fetching,
adapters, the ai-matching-service Normalization endpoint, shared contract
fixtures, the job-service Normalization client, then the deterministic pipeline
pieces (identity, duplicates, material change, presence) before the ingestion
orchestration that uses them, then admin services and APIs, the frontend, the
property tests, authorization and privacy tests, the local end-to-end test, the
scheduling-boundary documentation and final validation.

Conventions for every task:

- Backend paths are relative to `backend/services/job-service/` unless the task
  names `ai-matching-service`. They follow `structure.md`: routers in
  `app/api/`, logic in `app/services/`, outbound calls only in `app/clients/`,
  models in `app/models/`, schemas in `app/schemas/`. Provider adapters live in
  `app/adapters/`, as the design states.
- Exactly one job-service Alembic revision is added (task 1.2,
  `0006_external_job_feed`), generated with autogenerate and reviewed by hand.
  Apply it to an empty database to prove it runs alone. ai-matching-service gets
  no migration: it stores nothing for this feature.
- Never import another service's code. Nothing feed-related goes into
  `backend/shared/`.
- Tests never contact a live Provider, AWS or a peer service. Adapters run
  against recorded fixtures and a fake `SafeFetcher`; job-service uses a fake
  Normalization client.
- Every new setting goes into the owning service's `.env.example` with a local
  default, and an invalid value stops start-up naming the setting without
  echoing it.
- Every user-facing frontend string uses `t('externalJobs.*')` keys with EN, AR
  and HE entries.
- A backend task is done when `uv run ruff check .`, `uv run ruff format
  --check .`, `uv run mypy .` and `uv run pytest` pass in each affected service.
  A frontend task is done when `npm run lint && npm run format:check && npm run
  typecheck && npm run test && npm run build` pass in `frontend/`.
- Property-based tests use Hypothesis with `@settings(max_examples=100)` and a
  comment `# Feature: external-job-feed, Property N: ...`.

## Tasks

- [x] 1. job-service: enums, models and the single Alembic revision
  - [x] 1.1 Add enums and the feed models
    - Add `Provider`, `Presence`, `NormalizationStatus`, `ReviewStatus`, `SourceRunOutcome`, `IngestionRunOutcome` and `RejectionReason` to `app/models/enums.py`
    - Create `ExternalCompany`, `ExternalSource`, `SourceApproval`, `IngestionRun`, `SourceRun`, `ExternalJob`, `ExternalJobVersion`, `DuplicateFlag`, `ExternalJobReviewHistory` and `ExternalJobPresenceHistory`, one file per aggregate under `app/models/`, with the columns, `uq_external_source_provider_identifier`, `uq_external_job_source_key`, the CHECK constraints and the partial `ix_review_queue` index from the design
    - Make both history models raise on update and delete
    - Export all models from `app/models/__init__.py` so Alembic autogenerate sees them
    - _Requirements: 1.2, 1.8, 1.9, 2.1, 7.1, 7.2, 8.1, 9.1, 9.8, 12.1, 21.1, 21.2, 21.3, 21.4, 22.2_

  - [x] 1.2 Generate and review the Alembic revision `0006_external_job_feed`
    - Run autogenerate for all new tables, then review by hand: enum names, named CHECK constraints mirroring the models, both unique constraints, the partial review-queue index, foreign keys, and manual enum `.drop()` calls in `downgrade()`
    - Add `external_job_review_history_immutable` and `external_job_presence_history_immutable` triggers rejecting UPDATE and DELETE, in the same style as `job_status_history_immutable`
    - Enable `pg_trgm` in the revision for description similarity; downgrade must not drop an extension other revisions use
    - Verify upgrade on an empty database and downgrade; extend `tests/test_migrations.py` to assert the tables, both unique constraints and both triggers exist
    - _Requirements: 9.8, 12.2, 21.4, 22.2_

  - [x] 1.3 Update the demo-purge specification
    - Add the history-immutability triggers to `demo_purge.SPEC.suspended_triggers`
    - Add `external_company`, `external_source`, `source_approval`, `ingestion_run`, `source_run`, `duplicate_flag` and the unlinked feed rows to `SPEC.ignored` with the reason "feed configuration and runs outside the demo dataset's job/account scope", and let rows linked to a Job stay reachable through `external_job.linked_job_id`
    - Confirm the existing "every table is reachable or ignored" test passes
    - _Requirements: 26.6_

- [x] 2. job-service: settings and schemas
  - [x] 2.1 Add `ExternalJobSettings` and `.env.example` entries
    - Add settings for the minimum interval (default 20 h), `Missing_Threshold` (default 2, at least 1), suspicious-run ratio (default 0.5), fetch limits (timeout default 10 s and at most 30, response size, requests and jobs per Source, redirects, rate-limit budget), source-content maximum size and retention days, the open-ended expiry window (default 30 days), duplicate thresholds (0.85 and a lower one), Normalization concurrency (default 5) and attempts, `EXTERNAL_JOB_MANUAL_TRIGGER` (default `false`), `AI_MATCHING_SERVICE_BASE_URL`, `AI_MATCHING_CLIENT_TIMEOUT_SECONDS` and `JOB_NORMALIZATION_INTERNAL_API_KEY`
    - Add a start-up validator that refuses a minimum interval below 1 hour outside `APP_ENV=dev`, refuses the placeholder key outside dev, and names the setting without echoing its value
    - Document every key in `.env.example`; set `EXTERNAL_JOB_MANUAL_TRIGGER=true` there
    - _Requirements: 4.5, 4.10, 4.11, 6.6, 7.11, 14.2, 14.6, 26.2, NFR 1.3_

  - [x] 2.2 Add Pydantic schemas and error classes
    - Add request and response schemas under `app/schemas/` for companies, sources, source approval, ingestion runs and source runs, review items (list, detail, approve, reject), duplicate flags, normalized job fields, the needs-processing list and the review count; HL_Admin-only shapes are separate schemas, never a Job schema with fields blanked out
    - Add `IngestionInProgress`, `ReviewItemConflict` and `SourceConflict` service errors and map them once in `app/api/errors.py` (409 `conflict`, `ingestion_in_progress`, `review_item_expired`, `duplicate_flag_confirmation_required`)
    - _Requirements: 1.6, 1.7, 1.8, 2.2, 6.5, 12.6, 15.2, 15.3, 16.5, 16.9, 17.2, 20.1_

- [x] 3. job-service: adapter interface and safe fetching
  - [x] 3.1 Add the adapter interface and registry skeleton
    - Create `app/adapters/base.py` with `ExternalSourceJob`, `MalformedRecord`, `FetchResult`, `SourceConfig`, the `ExternalJobSourceAdapter` Protocol and an `ADAPTERS` mapping that starts empty and is filled by tasks 4.1 and 4.2
    - Add a `get_adapter(provider, app_env)` lookup that raises for a Provider with no Adapter and for `fixture` outside `APP_ENV=dev`
    - Add source-configuration validation (`external_source_rules.py`) for identifiers and URLs by Provider, including that `structured_page` names exactly one page URL
    - _Requirements: 1.6, 1.7, 2.4, 2.5, 2.6, 2.7, 3.1, 3.2, 3.3, 3.4_

  - [x] 3.2 Implement `SafeFetcher`
    - Create `app/services/safe_fetch.py` with `FetchLimits`, `UrlBlocked`, `RateLimited`, `AccessDenied`, `ResponseTooLarge`, `HostLock` and `HttpSafeFetcher`
    - Accept only `http` or `https` URLs with a host and no credentials; resolve the host and refuse loopback, private, link-local, multicast and other non-public addresses; re-apply both checks to every redirect, follow at most 3 and refuse a scheme change
    - Apply the timeout, response-size cap and per-Source request cap; one outstanding request per Provider host; the User-Agent from settings naming the Platform and an HL contact address
    - Retry timeout, connection error and 5xx at most twice with growing waits; honour `Retry-After` on 429 and 503 within the time budget, else raise `RateLimited`; raise `AccessDenied` on 401, 403, login or bot-check pages and never retry
    - Add a robots.txt check used by `structured_page`
    - Inject the resolver and clock so tests need no network
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.9, 7.5, NFR 2.2_

  - [x] 3.3 Write unit tests for `SafeFetcher`
    - Cover `javascript:`, `file:`, credentials in the URL, a loopback literal, a private literal, a hostname resolving to a private address and a redirect chain ending at a private address; over-large body; more than 3 redirects; timeout with retry and bounded give-up; 429 within and beyond the budget; 403 without retry; robots.txt allowed, disallowed and missing
    - Use a fake resolver and fake transport; no live request
    - _Requirements: 4.2, 4.3, 4.4, 4.5, 4.7, 4.8, 4.9, 7.5, 27.3_

- [x] 4. job-service: provider adapters
  - [x] 4.1 Implement the `fixture` adapter and its fixtures
    - Create `app/adapters/fixture.py` reading recorded JSON from a configured fixtures directory, with sample jobs in English, Arabic and Hebrew, one job with no closing date, one with instruction-like text and one malformed record; register it in `ADAPTERS`
    - Reject a `fixture` Source when `APP_ENV` is not `dev` at create, edit and read time
    - _Requirements: 2.7, 3.1, 3.4, 3.5, 3.6, 26.1_

  - [x] 4.2 Implement the Greenhouse adapter and its recorded fixtures
    - Create `app/adapters/greenhouse.py` for the public job-board API: request only the host fixed in code with the board token as data, map each record to `ExternalSourceJob`, omit and report records lacking a title or Canonical_Source_URL, and raise a malformed-response error for an unparseable body
    - Record fixtures under `tests/fixtures/greenhouse/`: a full list, an empty list and a list with malformed records; register the adapter in `ADAPTERS`
    - Take every HTTP call from the injected `SafeFetcher`; the adapter never opens its own client
    - _Requirements: 3.1, 3.2, 3.4, 3.5, 3.6, 3.8, 4.1, 7.6_

  - [x] 4.3 Write adapter unit tests
    - Run each adapter against its fixtures through a fake `SafeFetcher`: full list, empty list, malformed record, timeout, 429, 403 and malformed body
    - Assert that no adapter, registry entry or setting can add a Provider at run time, and that no LinkedIn, Indeed or link-following adapter exists
    - _Requirements: 2.4, 2.5, 3.5, 3.8, 27.1, 27.2_

  - [ ]* 4.4 Document the adapter template
    - Add a short "Adding a Provider" section to `README.md` listing the one file, one registry entry and one fixtures directory a new Provider needs, and that nothing in ingestion, review or the Frontend changes; add no adapter code for other Providers
    - _Requirements: 3.7_

- [x] 5. ai-matching-service: Normalization endpoint
  - [x] 5.1 Add the internal key setting and dependency
    - In `backend/services/ai-matching-service/app/core/config.py` add `JOB_NORMALIZATION_INTERNAL_API_KEY`, refused as a placeholder outside `APP_ENV=dev` through the existing placeholder check; document it in `.env.example`
    - Add `require_job_normalization_key` to `app/api/deps.py`: constant-time compare of the `X-Internal-Api-Key` header, 401 on mismatch, distinct from the existing `INTERNAL_SERVICE_KEY`
    - _Requirements: 10.2, 20.6, NFR 1.3_

  - [x] 5.2 Add the Normalization schemas
    - Create `app/schemas/job_normalization.py` with `NormalizeJobIn` (`extra="forbid"`, source content at most 200,000 characters), `EvidenceSpan`, `NormalizedField` and `NormalizedJobOut` as in the design
    - _Requirements: 10.2, 10.3, 10.5, 10.13, 11.5_

  - [x] 5.3 Add `ModelClient.extract_job` and the deterministic local implementation
    - Add `JobFieldDraft` and `extract_job` to the `ModelClient` Protocol in `app/services/model_client.py`
    - Implement `StubModelClient.extract_job` offline and deterministic: find title and location literally, employment type and seniority only when a word appears literally, split requirements from preferred qualifications by the preferred/desired/plus rule, find a closing date only from an explicit date token, and give every draft its literal span
    - Add no network, tool or state-changing capability to the model path
    - _Requirements: 10.4, 10.7, 11.2, 11.3, 11.4_

  - [x] 5.4 Implement `ground_job` and the post-validation
    - Create `app/services/job_normalization.py` with `ground_job` (keep only drafts whose span equals their value up to case and whitespace, one draft per single-valued field), the skill-list trimming (at most 50, 60 characters, no case-insensitive duplicates, none in both lists, a warning per dropped value), markup stripping of the description, the `instruction_like_content` warning, and assembly of `NormalizedJobOut` that discards everything outside the schema
    - Keep the source language and never translate; store nothing; log identifiers, outcome and timing only
    - _Requirements: 10.3, 10.5, 10.6, 10.8, 10.9, 11.1, 11.2, 11.3, 11.5, 11.6, 11.9, 11.10, NFR 4.1_

  - [x] 5.5 Add the router and wire it
    - Create `app/api/internal_job_normalization.py` with `POST /internal/v1/jobs/normalize` behind `require_job_normalization_key`, include it in `app/api/router.py`, and keep it out of any public route table
    - _Requirements: 10.2, 10.7, 20.6, 22.3_

  - [x] 5.6 Write ai-matching-service tests
    - Cover 401 without a valid key and no model call; schema-shaped response; instruction-like text yielding only schema fields plus the warning; "Python preferred" next to "5 years Java required"; missing fields returning null; employment type and seniority never guessed from the title; Arabic and Hebrew sources keeping their language; no invented value; no stored source content
    - Run with no job-service running
    - _Requirements: 10.2, 10.4, 10.6, 10.8, 11.1, 11.2, 11.3, 11.6, 11.11, 20.6, 22.5_

- [x] 6. Shared Normalization contract fixtures
  - [x] 6.1 Add the ai-matching-service half
    - Generate `NormalizedJobOut.model_json_schema()` into `backend/services/ai-matching-service/tests/contracts/` together with request and response example files, and add a test asserting the models still match the committed schema and that each example validates
    - _Requirements: 22.3, 22.6_

  - [x] 6.2 Add the job-service half and the fake client
    - Copy the schema and examples to `backend/services/job-service/tests/contract/fixtures/job_normalization.v1.*`, add a test that `NormalizeJobIn` and `NormalizedJobRead` round-trip every example, and build the fake `NormalizationClient` in `tests/fakes.py` from the same example responses, with a switch to raise `NormalizationUnavailableError`
    - _Requirements: 22.5, 22.6, 27.1_

- [x] 7. job-service: Normalization client
  - [x] 7.1 Implement the typed client
    - Create `app/clients/ai_matching.py` with `NormalizedJobRead`, `NormalizationUnavailableError`, `NormalizationInvalidResponseError`, the `AiMatchingNormalizationClient` Protocol and `HttpAiMatchingNormalizationClient` posting to `/internal/v1/jobs/normalize` with `X-Internal-Api-Key` and the configured timeout
    - Map timeout, connection error, non-200 and a body failing validation to the two errors, with fixed messages that carry no internal address, key or peer body
    - Add a client factory choosing the HTTP client or a local stub from settings
    - _Requirements: 10.1, 10.11, 22.1_

  - [x] 7.2 Write client tests
    - Success, timeout, unreachable, error status and invalid body for the client, with assertions that no address or key appears in any raised message; use a mock transport
    - _Requirements: 10.11, 22.1, 22.5_

- [x] 8. job-service: identity and idempotent upsert
  - [x] 8.1 Implement identity, content hashing and the upsert
    - Create `app/services/identity_dedupe.py` with `compute_identity_key` (Provider job id, else normalized Canonical_Source_URL, else a deterministic digest of company, title and location), a content-hash function over normalized source content, source-content sanitising (remove executable markup, cap at the configured size, record truncation) and `upsert_external_job` using `INSERT ... ON CONFLICT (external_source_id, provider_job_key) DO UPDATE`
    - Return whether the job is new, unchanged or changed; create no version and make no Normalization call when the hash equals the current version's; use no AI similarity anywhere
    - Treat a duplicate-write conflict as a retried write, not a failure
    - _Requirements: 8.2, 8.3, 9.1, 9.2, 9.3, 9.4, 9.5, 9.6, 9.8_

  - [x] 8.2 Write unit tests
    - Three-tier identity key, upsert under a simulated unique-constraint conflict, hash short-circuit, truncation flag, markup removal, and two overlapping upserts leaving one row
    - _Requirements: 8.3, 9.1, 9.2, 9.5, 9.8, 27.4, 27.5_

- [x] 9. job-service: duplicate detection
  - [x] 9.1 Implement `find_duplicates`
    - Create `app/services/duplicate_detection.py` comparing a version with External_Jobs of the same company in other Sources and with non-Closed Jobs whose company name equals the External_Company display name, using only company, normalized title, location, Canonical_Source_URL, Apply_URL and `pg_trgm` description similarity
    - Return `strong` when title and location match and similarity meets the threshold, or a URL matches; `possible` when some but not all signals meet the lower threshold; persist `DuplicateFlag` rows; never change, merge, hide or reject any compared record
    - Make the result a pure function of the inputs
    - _Requirements: 12.1, 12.2, 12.3, 12.4, 12.7_

  - [x] 9.2 Write unit tests
    - Fixed signal combinations for `strong`, `possible` and none; an uncertain case that keeps both records; same inputs giving the same flag on every run; compared records unchanged
    - _Requirements: 12.2, 12.3, 12.4, 12.7, 27.4_

- [x] 10. job-service: material change
  - [x] 10.1 Implement `is_material_change` and review-status assignment
    - Create `app/services/material_change.py` comparing the nine Material_Fields against the last version with Review_Status `Approved` or `Rejected`; add `assign_review_state` returning `new`, `change`, `change_of_rejected`, copy-last-decision or closing-date-only outcomes
    - Replace a pending older version in the single Review_Item per External_Job and keep the older version in history
    - Derive Review_Status only from stored admin decisions, never from Normalized_Job content or warnings
    - _Requirements: 11.7, 13.1, 13.2, 13.7, 13.8, 17.3, 17.4_

  - [x] 10.2 Write unit tests
    - Each Material_Field alone, a non-material change copying the last decision, a closing-date-only change adding no Review_Item, a rejected version staying rejected on equal content, a change of a rejected job carrying the earlier reason, and a newer version replacing a pending older one
    - _Requirements: 13.1, 13.2, 13.7, 13.8, 17.3, 17.4, 27.4_

- [x] 11. job-service: presence, expiry and content retention
  - [x] 11.1 Implement Presence transitions
    - Create `app/services/presence.py` applying one successful read to a Source's External_Jobs: absent jobs move to `Missing` and to `Expired` at `Missing_Threshold` consecutive absences, closing dates that have passed expire at the next run, a returning `Missing` job becomes `Listed` with nothing else changed, a returning `Expired` job becomes `Listed` and gets a new version and Review_Item when its content differs or was deleted
    - Leave Presence unchanged for a failed or `suspicious` Source_Run; remove an expired pending item from the Review_Queue and refuse its approval; append an `ExternalJobPresenceHistory` row per change; never delete a record
    - _Requirements: 7.10, 7.11, 14.1, 14.2, 14.3, 14.4, 14.7, 14.8, 14.9, 21.3_

  - [x] 11.2 Close and extend Linked_Jobs through existing transitions
    - When an approved External_Job expires, close its Linked_Job through the existing close transition with reason `Expired` and the System_Actor, with a status-history entry
    - While an approved External_Job is `Listed` and the source states no closing date, keep the Linked_Job's expiry date at least the configured number of days ahead through the existing Job edit rules
    - Never create, edit or close a Job any other way than these two
    - _Requirements: 14.5, 14.6, 19.1, 19.4_

  - [x] 11.3 Implement source-content retention
    - Create `app/services/content_retention.py` deleting stored source content of versions whose External_Job is `Rejected` or `Expired` for longer than the configured retention, keeping the rest of the record and keeping content for every version that is the basis of an existing Linked_Job
    - _Requirements: 8.5, 8.6_

  - [x] 11.4 Write unit tests
    - Missing then Expired at the threshold, re-listing from Missing and from Expired, closing-date expiry, a failed or suspicious read leaving Presence unchanged, Linked_Job closed with `Expired` and the System_Actor, the expiry floor, retention deleting only content, and no deletion of any record
    - _Requirements: 8.5, 8.6, 14.1, 14.2, 14.3, 14.5, 14.6, 14.7, 14.8, 14.9, 27.4_

- [x] 12. job-service: ingestion orchestration, lock and CLI
  - [x] 12.1 Implement run and Source_Run records and Source selection
    - Create `app/services/ingestion_runs.py` creating `IngestionRun` and `SourceRun` rows, selecting Enabled Sources whose minimum interval has passed (optionally one Source), recording `skipped_not_approved` for a non-`fixture` Source without an approval, and computing the Ingestion_Run outcome (`succeeded`, `partial`, `failed`)
    - Store error category and message from a fixed vocabulary that carries no source content, credential or internal address
    - _Requirements: 2.3, 2.8, 4.10, 5.1, 6.1, 7.1, 7.2, 7.3, 7.8, 21.5_

  - [x] 12.2 Implement per-Source processing
    - Create `app/services/ingestion.py` with the per-Source routine: check the URL rules, call the Adapter through `SafeFetcher`, map fetch outcomes to Source_Run outcomes (`blocked_url`, `blocked_by_robots`, `rate_limited`, `access_denied`, `malformed_response`, `failed`), apply the `suspicious` guard, upsert jobs and versions, run duplicate detection and review-state assignment, update Presence, and commit the Source in its own transaction
    - Call Normalization after the Source's commit with bounded concurrency; on failure set `Failed`, keep the version, never fail the Source_Run, and stop retrying after 3 attempts; start each run by retrying `Pending` and `Failed` versions regardless of fresh reads
    - Keep versions with Normalization_Status `Pending` or `Failed` out of the Review_Queue
    - Roll back only the failing Source on a database error and continue with the next Source
    - _Requirements: 4.1, 7.4, 7.5, 7.6, 7.7, 7.10, 7.11, 9.5, 9.6, 10.1, 10.10, 10.11, 10.12, 22.7, NFR 2.2, NFR 2.3, NFR 4.1_

  - [x] 12.3 Implement `run_external_job_ingestion`, the lock and the summary
    - Add `IngestionService.run_external_job_ingestion(trigger, actor_id, source_id)` calling 12.1 and 12.2 per Source, running the content-retention sweep at the end, and returning `IngestionRunResult`
    - Reuse `app/services/run_lock.py` with a new `EXTERNAL_JOB_INGESTION_LOCK_KEY`; a second call does nothing and reports the lock
    - Print and log one summary line with the run id and the counts, using identifiers, counts, outcomes and durations only
    - _Requirements: 5.1, 5.2, 5.3, 5.6, 7.8, 8.5, 21.5, NFR 2.1, NFR 2.2_

  - [x] 12.4 Add the CLI command
    - Add the `run-external-job-ingestion` subcommand to `app/cli.py` with an optional Source id, the same interface as `expiry-sweep-run` (one function, advisory lock, one-line result, distinct non-zero exit status naming the lock)
    - Start no in-process daily loop and add no scheduler or AWS call
    - _Requirements: 5.2, 5.3, 5.5, 6.1, 26.3, 26.5_

  - [x] 12.5 Write orchestration tests
    - Against the `fixture` Provider and the fake Normalization client: a second run over unchanged data gives 0 new, 0 changed and 0 additional Review_Items; per-Source fault isolation including an injected database failure; bounded retries; a Normalization failure and the 3-attempt limit; AI service down leaving versions `Pending` with a successful Source_Run; the suspicious guard; an overlapping run blocked by the lock with the distinct exit status; the one-line summary
    - _Requirements: 5.3, 5.6, 7.4, 7.5, 7.7, 7.11, 9.7, 10.11, 22.7, 27.4, 27.5_

- [x] 13. job-service: companies, sources and approval
  - [x] 13.1 Implement the companies and sources service
    - Create `app/services/external_companies.py` with create, list (Sources, Provider, Enabled state, last Source_Run outcome and time), edit, remove, approve (basis note required, records account and time, marks Enabled), disable and re-enable
    - Store new Sources as not Enabled; any configuration edit or removal switches the Source to not Enabled and needs a new approval; reject Providers outside the allowlist, bad identifiers and URLs, and a duplicate `(provider, source_identifier)` with a conflict error; keep history when a Source is disabled
    - Write an audit entry for each create, edit, approve, disable and remove, and re-check `Role.HL_ADMIN` in the service as `AdminJobService` does
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 2.1, 2.2, 20.4, 21.1_

  - [x] 13.2 Add the companies and sources router
    - Create `app/api/admin_external_companies.py` under `/admin/external-jobs/companies` with `require_role(Role.HL_ADMIN)` and include it in `app/api/router.py`
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 2.1, 20.1, 20.5_

  - [x] 13.3 Write service and API tests
    - Create, list, edit un-Enabling a Source, approve with and without a note, disable keeping history, unknown Provider, bad URL, duplicate conflict, `fixture` rejected outside dev, and audit entries written
    - _Requirements: 1.3, 1.5, 1.6, 1.7, 1.8, 2.1, 2.2, 2.7, 21.1_

- [x] 14. job-service: review queue, approval and rejection
  - [x] 14.1 Implement queue listing and review detail
    - Create `app/services/review_queue.py` with `list_queue` (oldest first, keyset pagination in the style of `job_queries.py`, filters for company, Provider, Source, kind, Duplicate_Flag strength and warnings), the queue count, the needs-processing list, and `read` returning the Normalized_Job beside the source content with evidence, confidence, warnings, Provenance, Duplicate_Flags (with the other record, its status and matched signals), differences per Material_Field against the last decided version and the current Linked_Job, `needs_value` markers, the earlier rejection reason where it applies, and the decision history
    - Return no data about any Candidate, Referrer or application, and never return source content outside HL_Admin responses
    - _Requirements: 8.4, 8.7, 12.5, 13.4, 15.1, 15.2, 15.3, 15.4, 15.5, 15.6, 17.4, 21.6, NFR 3.1_

  - [x] 14.2 Implement approval
    - Add `approve` to `ReviewQueueService`: lock the version row, re-check Review_Status and Presence, require a confirmation when a Duplicate_Flag exists, require every missing value (employment type, seniority, location or remote indication), build `JobCreateIn` from the possibly overridden fields (requirements as required skills, preferred qualifications as nice-to-have skills, company name from the External_Company unless overridden, application link from Apply_URL or Canonical_Source_URL, expiry from the closing date or approval date plus the configured window) and call the existing `JobService.create` with source `HL_Posted`
    - In one transaction write `linked_job_id`, the approval record, the confirmation and `Approved`; for a change review apply the approved values to the Linked_Job through the existing Job edit rules with the HL_Admin as actor; record only the names of changed fields
    - On a Job-rule failure create no Job and leave `Pending_Review`
    - _Requirements: 12.6, 13.3, 13.5, 14.4, 16.1, 16.2, 16.3, 16.4, 16.5, 16.6, 16.7, 16.8, 16.9, 16.10, 19.3_

  - [x] 14.3 Implement rejection and manual Normalization retry
    - Add `reject` (reason code required, optional note, records account, time, reason and note, creates no Job, leaves an existing Linked_Job open on a change review) and `retry_normalization` for `Failed` versions that resets the attempt counter and re-runs Normalization through the same client
    - Append a review-history entry for every status change
    - _Requirements: 10.12, 13.6, 17.1, 17.2, 17.5, 17.6, 21.2_

  - [x] 14.4 Add the review router
    - Create `app/api/admin_external_review.py` under `/admin/external-jobs/review-queue` (list, count, needs-processing, detail, approve, reject, retry) with `require_role(Role.HL_ADMIN)`, and include it in `app/api/router.py`
    - _Requirements: 15.1, 15.5, 16.1, 17.1, 20.1, 20.5_

  - [x] 14.5 Write review service and API tests
    - Exactly one `HL_Posted` Job with the expected fields and linkage created on approval and none before; approval blocked by a missing required value, an unconfirmed Duplicate_Flag and an expired item; Job-rule failure leaving `Pending_Review`; concurrent decisions giving a conflict naming the status; rejection with and without a reason; rejected content staying rejected; change review applying values and leaving the Linked_Job unchanged until approved; queue ordering, filters and pagination
    - _Requirements: 13.3, 13.5, 13.6, 14.4, 15.1, 16.1, 16.5, 16.8, 16.9, 17.1, 17.2, 17.5, 27.4, 27.6_

- [x] 15. job-service: ingestion runs API and manual trigger
  - [x] 15.1 Add the runs and trigger endpoints
    - Create `app/api/admin_external_ingestion.py` under `/admin/external-jobs/ingestion-runs`: list runs newest first, open a run with its Source_Runs, and `POST` to start a run for all Enabled Sources or one Source
    - Answer 404 when `EXTERNAL_JOB_MANUAL_TRIGGER` is `false`; when accepted answer at once with the run id and run the work in the background; answer 409 naming the active run while a run is in progress; include the router in `app/api/router.py`
    - _Requirements: 5.4, 6.2, 6.3, 6.4, 6.5, 7.9, 20.1, 20.5_

  - [x] 15.2 Write endpoint tests
    - Trigger disabled gives 404, accepted trigger returns the run id immediately, a second trigger gives a conflict naming the active run, run list order, and a failed or suspicious Source_Run exposing its category and message
    - _Requirements: 6.2, 6.3, 6.4, 6.5, 7.9, 27.4_

- [x] 16. Admin jobs view linkage
  - [x] 16.1 Add the external linkage to the admin job detail (job-service)
    - Extend the HL_Admin job detail schema and service with a separate optional block (Canonical_Source_URL, Review_Item id, Provider, External_Company) filled when the Job is a Linked_Job; leave every Candidate, Referrer, public and `JobContractRead` response unchanged
    - _Requirements: 16.11, 16.12, 19.5_

  - [x] 16.2 Show the linkage in the admin job detail page (frontend)
    - Show a "Came from the external job feed" panel with the Canonical_Source_URL as an external link opened with no opener and no referrer, and a link to the Review_Item; add the i18n keys in EN, AR and HE
    - _Requirements: 16.11, 24.3, 25.1_

- [x] 17. Frontend: foundation
  - [x] 17.1 Add types, paths and the API module
    - Create `frontend/src/lib/externalJobs/paths.ts` and `externalJobsApi.ts` (axios, through `lib/api.ts`) with types matching the schemas of task 2.2, and `externalJobErrorKey(error)` in the style of `lib/jobs/errors.ts` covering `validation_error`, `forbidden`, `not_found`, `conflict`, `duplicate_flag_confirmation_required`, `ingestion_in_progress`, `dependency_unavailable` and a generic fallback
    - _Requirements: 20.7, 23.8, 24.8_

  - [x] 17.2 Add the query and mutation hooks
    - Create `useExternalJobs.ts` with TanStack Query hooks for companies, sources, approval, disable and enable, runs, run trigger with polling of the active run, review queue, count, needs-processing list, review detail, approve, reject and retry; invalidate the queue and count after a decision
    - _Requirements: 23.7, 24.1, 24.7, 24.9_

  - [x] 17.3 Add navigation, routes and the i18n namespace
    - Add the `externalJobs` namespace to `en.json`, `ar.json` and `he.json` with the shared keys (titles, statuses, outcomes, errors, filters)
    - Add the HL_Admin-only nav entry `admin.external-jobs` in `lib/nav/navConfig.ts` with the Review_Queue count badge, the routes in `lib/routes/routes.ts` and `App.tsx` behind the existing admin `RouteGuard`, and the not-authorized redirect for other roles
    - Add `SourceStatusBadge.tsx` and `DuplicateFlagBadge.tsx` under `components/externalJobs/`, showing status and strength with text or an icon as well as colour
    - _Requirements: 20.7, 24.1, 25.1, 25.4_

- [x] 18. Frontend: companies, sources and runs pages
  - [x] 18.1 Build the companies and sources page
    - Create `AdminExternalCompaniesPage.tsx` listing External_Companies with their Sources, Provider, Enabled state and last Source_Run outcome and time, with disable and re-enable (a confirmation when disabling), reusing `Page`, `PageHeader`, `DataTable`, `ConfirmDialog` and the state components; add i18n keys in all three locales
    - Add Vitest tests for the list, the empty and error states and the disable confirmation
    - _Requirements: 23.1, 23.4, 23.5, 23.8, 24.10, 25.1_

  - [x] 18.2 Build the company and source forms and the approval dialog
    - Create `AdminExternalSourceFormPage.tsx` with RHF + Zod to create and edit a company and add a Source with the Provider chosen from the allowlist, and an approval dialog whose approve button stays disabled until the basis note is filled in; keep the user's input and show the translated Platform error on failure; add keys in all three locales
    - Add Vitest tests for validation, the approval gate and error handling
    - _Requirements: 23.2, 23.3, 23.8, 25.1, 25.5_

  - [x] 18.3 Build the ingestion runs page
    - Create `AdminExternalIngestionRunsPage.tsx` listing runs newest first, opening a run's Source_Runs with error category and message for failed and suspicious ones, and showing a "Run now" control for all Sources and for one Source only when the manual trigger is enabled, with the active run's state while it runs; add keys in all three locales
    - Add Vitest tests for the list, the failed and suspicious display and the trigger control shown and hidden
    - _Requirements: 6.3, 23.5, 23.6, 23.7, 25.1_

- [x] 19. Frontend: review queue and decisions
  - [x] 19.1 Build the review queue page and the needs-processing list
    - Create `AdminExternalReviewQueuePage.tsx` with the filters, columns and count of Requirement 15, oldest first, and a separate "needs processing" list with a retry action; add keys in all three locales
    - Add Vitest tests for filters, columns, count and retry
    - _Requirements: 10.12, 15.1, 15.2, 15.5, 24.1, 24.9, 25.1_

  - [x] 19.2 Build the review detail page
    - Create `AdminExternalReviewDetailPage.tsx` showing the Normalized_Job beside the source content, the evidence and confidence of each field, warnings, Provenance with the Canonical_Source_URL opened in a new tab with no opener and no referrer, Duplicate_Flags with the other record, the decision history, and for a change review the differences (`MaterialChangeDiff.tsx`, `NormalizedFieldDiff.tsx`)
    - Show every source and normalized value as text, never HTML; give source text its own direction and keep URLs and Latin skill names readable inside right-to-left text; add keys in all three locales
    - Add Vitest tests for the detail rendering in English and in right-to-left Arabic
    - _Requirements: 11.8, 11.9, 12.5, 13.4, 15.3, 21.6, 24.2, 24.3, 24.10, 25.1, 25.2, 25.3, 27.8_

  - [x] 19.3 Build the approve and reject flows
    - Add the approval form with editable fields, each `needs_value` field as a required input, and a confirmation when the item has a Duplicate_Flag; add the rejection dialog requiring a reason code with an optional note
    - After a successful decision return to the queue and show the next item; on a conflict show the current Review_Status and reload the item; announce the result to assistive technology; add keys in all three locales
    - Add Vitest tests for needs-value inputs, the duplicate confirmation, the reason requirement, the next-item flow and the conflict handling
    - _Requirements: 15.6, 16.5, 17.2, 24.4, 24.5, 24.6, 24.7, 24.8, 25.1, 25.5, 27.8_

- [x] 20. Frontend: localization, direction and accessibility checks
  - [x] 20.1 Add a locale parity test
    - Add a test asserting every `externalJobs.*` key exists in `en.json`, `ar.json` and `he.json`, and a check that the feed pages contain no hard-coded display string
    - _Requirements: 25.1_

  - [x] 20.2 Add RTL and accessibility tests
    - Render the companies, runs, queue and detail pages in Arabic and Hebrew and assert `dir`, logical layout, labelled form controls, keyboard operation, focus moving into a dialog and back to its trigger, and status shown by text or icon as well as colour; ensure no horizontal scroll at 360 px and 44 px touch targets in the layout classes
    - _Requirements: 25.2, 25.3, 25.4, 25.5, 25.6, 25.7, 27.8_

- [ ] 21. Property-based tests
  - [ ]* 21.1 Write property test for idempotent re-ingestion (job-service)
    - **Property 1: Re-ingesting unchanged content is a no-op**
    - **Validates: Requirements 9.5, 9.7, 9.9**

  - [ ]* 21.2 Write property test for identity (job-service)
    - **Property 2: Identity is content-independent and conflict-free**
    - **Validates: Requirements 9.1, 9.2, 9.4, 9.8**

  - [ ]* 21.3 Write property test for grounding (ai-matching-service)
    - **Property 3: Normalization never invents an untraceable value**
    - **Validates: Requirements 11.1, 11.5**

  - [ ]* 21.4 Write property test for skill-list rules (ai-matching-service)
    - **Property 4: Skill list rules are enforced deterministically**
    - **Validates: Requirements 11.10**

  - [ ]* 21.5 Write property test for duplicate classification (job-service)
    - **Property 5: Duplicate classification is a pure, order-independent function**
    - **Validates: Requirements 12.7**

  - [ ]* 21.6 Write property test for material change (job-service)
    - **Property 6: Material-change detection matches the Material_Fields definition exactly**
    - **Validates: Requirements 13.1, 13.2**

  - [ ]* 21.7 Write property test for Presence transitions (job-service)
    - **Property 7: Presence transitions never skip a state out of order**
    - **Validates: Requirements 14.1, 14.2, 14.3, 14.7, 14.8**

  - [ ]* 21.8 Write property test for URL validation (job-service)
    - **Property 8: SSRF URL validation rejects every non-public target**
    - **Validates: Requirements 4.2, 4.3**

- [x] 22. Authorization and privacy tests (job-service)
  - [x] 22.1 Write the authorization matrix test
    - For every feed endpoint (companies, sources, approval, runs, manual trigger, queue, count, detail, approve, reject, retry) assert HL_Admin succeeds, a Candidate and a Referrer get 403 and an anonymous caller gets 401; assert the service-layer role re-check by calling services directly with a non-admin actor; assert no public endpoint starts, reads or changes ingestion
    - _Requirements: 20.1, 20.2, 20.3, 20.4, 20.5, 27.7_

  - [x] 22.2 Write the nothing-visible-before-approval test
    - With an unapproved, a rejected, a missing and an expired item present, assert that candidate listing and reading, referrer listing, the public board and the Job_Read_Contract return nothing from them, that no Job exists for an unapproved External_Job, that the AI service receives only one version's source content per request, that Job responses carry no linkage fields and that source content is never returned to a Candidate, a Referrer or an anonymous caller
    - _Requirements: 8.7, 16.12, 18.1, 18.2, 18.3, 18.4, 18.5, 19.5, NFR 1.1_

- [x] 23. Integration and local end-to-end tests
  - [x] 23.1 Write the integration test for the full pipeline
    - Marked, skipped without `DATABASE_URL`: a `fixture` Source is created, approved, ingested twice, reviewed, approved and rejected through the real routers and services with the fake Normalization client; assert the Linked_Job is created once, a material change returns to the queue, a disappearing job closes its Linked_Job, and the Job is visible to the existing Job_Read_Contract unchanged
    - _Requirements: 9.7, 13.1, 14.5, 16.1, 19.1, 19.5, 22.5, 26.1, 27.6_

  - [x] 23.2 Add the black-box end-to-end scenario
    - Add `backend/tests/e2e/external_jobs/` using the shared `harness.py`: with job-service and ai-matching-service running locally, the `fixture` Provider and the deterministic local model, ingest, review, approve, then read the job through `/candidate/jobs` and the public board; an unapproved, rejected and expired item stays invisible
    - Require no AWS account, model credential or network
    - _Requirements: 18.5, 19.1, 22.5, 26.1, 27.9_

- [x] 24. Scheduling boundary documentation
  - [x] 24.1 Document the Ingestion_Entrypoint
    - Add a section to job-service `README.md` documenting `python -m app.cli run-external-job-ingestion [source_id]`, its exit statuses, the advisory lock, the recommended schedule (once a day) and that infra-baseline (spec 12) only has to schedule this command; add no infrastructure file, scheduler or cloud resource
    - Cross-check that every new setting appears in `.env.example`
    - _Requirements: 5.5, 26.2, 26.4, 26.5_

- [x] 25. Final validation checkpoint
  - Run `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy .` and `uv run pytest` in `backend/services/job-service` and `backend/services/ai-matching-service`; run `npm run lint && npm run format:check && npm run typecheck && npm run test && npm run build` in `frontend/`
  - Apply migration `0006_external_job_feed` alone to an empty database, run the local end-to-end test, and confirm no AWS resource, live Provider or model credential is required; ask the user if questions arise
  - _Requirements: 26.1, 27.9_

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP. The eight property tests are optional, but the unit, authorization, privacy and end-to-end tests that requirements 18.5 and 27 mandate are not, and they guard the PRD invariants (nothing is published without an HL_Admin; the AI never invents a requirement).
- The order differs from a simple pipeline reading: duplicate detection (9), material change (10) and presence (11) come before the ingestion orchestration (12) because the orchestration calls all three.
- Provider adapters other than Greenhouse and `fixture` are not tasks. Task 4.4 only documents the template.
- Tasks 17.3, 18.1, 18.2, 18.3, 19.1, 19.2, 19.3 and 16.2 all edit the three locale files, so they are in separate waves. Task 15.1 and 13.2 and 14.4 all edit `app/api/router.py`, so they are in separate waves too.
- Open questions in `requirements.md` (the legal check and PRD addendum for D-10, the first companies, the default values) do not block these tasks. The legal check must be resolved before release, not before coding.
- Spec 12 (infra-baseline) may be incomplete. Nothing here waits for it; task 24.1 only documents what it later schedules.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "2.1", "3.1", "5.1", "5.2"] },
    { "id": 1, "tasks": ["1.2", "2.2", "3.2", "4.1", "5.3", "6.1"] },
    { "id": 2, "tasks": ["1.3", "3.3", "4.2", "5.4", "7.1", "8.1", "9.1", "10.1", "11.1", "12.1"] },
    { "id": 3, "tasks": ["4.3", "4.4", "5.5", "6.2", "7.2", "8.2", "9.2", "10.2", "11.2", "11.3", "12.2", "13.1", "14.1", "21.1", "21.2", "21.3", "21.4", "21.5", "21.6", "21.7", "21.8"] },
    { "id": 4, "tasks": ["5.6", "11.4", "12.3", "13.2", "14.2", "17.1"] },
    { "id": 5, "tasks": ["12.4", "13.3", "14.3", "15.1", "16.1", "17.2", "17.3"] },
    { "id": 6, "tasks": ["12.5", "14.4", "15.2", "24.1", "18.1"] },
    { "id": 7, "tasks": ["14.5", "22.1", "22.2", "18.2"] },
    { "id": 8, "tasks": ["23.1", "18.3"] },
    { "id": 9, "tasks": ["19.1", "23.2"] },
    { "id": 10, "tasks": ["19.2"] },
    { "id": 11, "tasks": ["19.3"] },
    { "id": 12, "tasks": ["16.2"] },
    { "id": 13, "tasks": ["20.1", "20.2"] }
  ]
}
```
