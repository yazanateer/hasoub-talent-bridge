# Implementation Plan

**Status:** approved (2026-11-09)

<!--
Rules for this file (Kiro parses this syntax; keep it exact):
- Every task is a coding activity: write, modify or test code. No deployment,
  no "gather user feedback", no manual QA steps.
- Tasks are ordered so each one builds on the previous and leaves the project
  in a working state.
- Every task references the requirement(s) it satisfies.
- Sub-tasks use decimal numbering (2.1, 2.2). Keep nesting to two levels.
- `- [ ]*` marks an optional task (nice-to-have; can be skipped).
- Mark a task `[x]` only after it is implemented and verified.
-->

## Overview

This plan implements `matching-and-scoring` across `ai-matching-service` (the
owner of every new artifact: snapshots, match results, guidance, search,
shortlist, override log), two small additive contracts in `candidate-service`
(eligible confirmed profiles, the ai-usable notes contract, the override timeline
event, and a profile-confirmed notification), and three frontend pages. Jobs and
admin notes do not exist yet (specs 7 and 6): this plan consumes their published
contracts through typed clients with a `fixture` job source and a `none` notes
source selected by configuration, so the whole feature runs and is tested locally
with no cloud account and no dependency on those specs' timing.

The scoring core is deterministic; the `Model_Client_Interface` only phrases
explanations, guidance and parses the admin's query, and every model output passes
a grounding step that drops anything not backed by provided evidence. Human-only
notes are excluded by data path: the only notes endpoint is spec 6's
AI_Notes_Contract, which reads only the AI-usable note table. Backend is Python 3.12 (uv),
frontend TypeScript/React (npm). Checks per affected service: `uv run ruff check
.`, `uv run ruff format --check .`, `uv run mypy .`, `uv run pytest`; frontend:
`npm run lint && npm run format:check && npm run typecheck && npm run test && npm
run build`. The one new runtime dependency is `pgvector` (MIT).

- [x] 1. candidate-service: internal matching contract (C1, C6; C2 is the spec 6 contract)
  - [x] 1.1 Configuration and the internal-key dependency
    - Add `INTERNAL_SERVICE_KEY` (default `dev-internal-key`) to
      `backend/services/candidate-service/app/core/config.py` and `.env.example`;
      add `require_internal_key` to `app/api/deps.py` (constant-time compare of
      the `X-Internal-Key` header, 401 on mismatch)
    - _Requirements: 8.5, NFR 1.1_
  - [x] 1.2 Timeline event type for the override
    - Add `TimelineEventType.MATCH_OVERRIDE_RECOMMENDED = "match_override_recommended"`
      to `app/models/enums.py`. Spec deviation found at execution: the column is a
      native PostgreSQL enum (`candidate_timeline_event_type`), so the value needs
      an Alembic revision (`0005_match_override_event`) adding it with
      `ALTER TYPE ... ADD VALUE IF NOT EXISTS`, the same pattern as `0003`
    - Revised 2026-11-11 on merging main: specs 5 and 6 took `0005` and `0006`, so
      the revision is `0007_match_override_event` with `down_revision`
      `0006_candidate_file_tables`
    - _Requirements: 4.5, NFR 2.1_
  - [x] 1.3 MatchingExportService
    - Create `app/services/matching_export.py` with `list_eligible(since, cursor,
      limit)` and `get_eligible(record_id)` building `EligibleProfile` from
      `CandidateRecord` (current rows only) plus `CvService.current_confirmed_facts`;
      `facts_version_id`/`facts` are null until a version is Confirmed; contact
      fields (`contact_email`, `phone_number`) are never included;
      `ai_usable_notes(record_id)` returns an empty list with fingerprint `"none"`
      and is written as a query with the predicate `tier = 'ai_usable'` ready for
      the spec-6 table; `append_override_event(event)` reuses `TimelineService.append`
      and is idempotent on `detail.idempotency_key`
    - Done 2026-11-09. The service returns dataclasses (`EligibleProfile`,
      `EligibleProfilePage`, `AiUsableNotes`, `OverrideEvent`); 1.4 maps them to
      the Pydantic schemas. `updated_at` on an item is the later of the profile
      change and the facts confirmation so a `since` pull sees confirmations.
      The C2 statement is defined but gated by `NOTES_TABLE_EXISTS = False`
      until spec 6 creates `candidate_admin_note` (columns assumed: id, body,
      updated_at, record_id, tier); spec 6 flips the flag.
    - Revised 2026-11-11 on merging main: spec 6 already ships C2 as its
      AI_Notes_Contract (`GET /internal/candidates/{record_id}/ai-notes`), so
      `ai_usable_notes`, the gated statement, `AiUsableNotes` and the fingerprint
      helper were removed from this service (design.md revision note). C1 and C6
      now also treat an erased record (`erased_at` set) as absent.
    - Defect found and fixed 2026-11-11 while building task 6: C1 exported
      `facts` verbatim, and Confirmed_CV_Facts include the contact details the
      CV carries (`email`, `phone`, `profile_url`), so they reached
      ai-matching-service although the design says contact fields are not in
      this contract. `matching_facts` now leaves out every fact whose name marks
      a contact detail. An integration test of 1.6 had asserted the leaked email
      as the expected value; it is corrected. Task 9 must apply the same rule
      when it builds the snapshot, as a second layer.
    - _Requirements: 5.9, 6.1, 4.5, NFR 1.3_
  - [x] 1.4 Internal router and schemas
    - Create `app/schemas/matching_export.py` (`EligibleProfileOut`,
      `EligibleProfilePageOut`, `NotesOut`, `TimelineEventIn`) and
      `app/api/internal_matching.py` with `GET /internal/matching/profiles`,
      `GET /internal/matching/profiles/{record_id}`, `GET /internal/matching/notes`,
      `POST /internal/matching/timeline-events` (204, idempotent), all behind
      `require_internal_key`; include it in `app/api/router.py`
    - Done 2026-11-09. `limit` is `Query(ge=1, le=200)`, default 100; `since` is an
      ISO datetime; `TimelineEventIn.event_type` is the literal
      `match_override_recommended`. Router-level dependency makes the key check
      run before body validation, so a wrong key is always 401.
    - Revised 2026-11-11 on merging main: `NotesOut` and
      `GET /internal/matching/notes` were removed; the router has three routes.
    - _Requirements: 5.9, 6.1, 4.5_
  - [x] 1.5 Profile-confirmed notification (C3)
    - Extend `app/clients/ai_matching.py` (`AiMatchingClient` Protocol +
      `HttpAiMatchingClient`) with `notify_profile_confirmed(record_id,
      facts_version_id)` posting to `/internal/profile-events` with the internal
      key; call it at the end of `CvService.confirm` after the commit, catching
      `AiMatchingUnavailableError` and logging it so confirmation never fails
      because matching is down
    - Done 2026-11-09. `HttpAiMatchingClient` takes `internal_key` (from
      `INTERNAL_SERVICE_KEY`) and sends it only on `/internal/profile-events`,
      never on the parse routes. The C3 body also carries `occurred_at` =
      `confirmed_at`, as the design's contract shows.
    - _Requirements: 7.1_
  - [x] 1.6 candidate-service tests for the contract
    - Unit: export excludes contact fields and unconfirmed records; notes query
      text contains the `ai_usable` predicate; timeline event idempotency.
      Integration (marked, skipped without `DATABASE_URL`): the four endpoints
      with and without the internal key; `confirm` still succeeds when the fake
      ai-matching client raises
    - Done 2026-11-09. Unit coverage lives in `tests/services/test_matching_export.py`,
      `tests/api/test_internal_matching_api.py` and `tests/clients/test_ai_matching.py`;
      the marked integration flow is `tests/integration/test_internal_matching_flow.py`
      (eight tests over the real app and database). The integration tests were
      written without a local PostgreSQL.
    - Correction 2026-11-11: they do not run in CI either. `.github/workflows/ci.yml`
      runs `uv run pytest` with no database service, so every test marked
      `integration` is skipped there. They were executed locally the same day
      and pass after two test fixes (see Notes).
    - Revised 2026-11-11 on merging main: the notes tests were replaced by a test
      that the export module imports no note model, a 404 for the removed route,
      and erased-record tests; spec 6's fakes gained `notify_profile_confirmed`.
    - _Requirements: 5.9, 6.1, 4.5, 7.1, NFR 1.3_

- [x] 2. ai-matching-service: dependencies and configuration
  - [x] 2.1 Add `pgvector` and the new settings
    - Add `pgvector` (MIT) to `backend/services/ai-matching-service/pyproject.toml`
      and run `uv sync`; extend `app/core/config.py` with
      `IDENTITY_SERVICE_BASE_URL`, `IDENTITY_CLIENT_TIMEOUT_SECONDS` (≤ 10),
      `INTERNAL_SERVICE_KEY`, `JOB_SOURCE_KIND` (`fixture`), `JOB_SERVICE_BASE_URL`,
      `JOB_FIXTURE_PATH`, `NOTES_SOURCE_KIND` (`none`), `EMBEDDING_CLIENT_KIND`
      (`local`), `EMBEDDING_DIMENSION` (`1024`), `BAND_RECOMMENDED_MIN` (`70`),
      `BAND_POSSIBLE_MIN` (`50`), `MATCH_RECONCILE_INTERVAL_SECONDS` (`300`),
      `MATCH_MAX_ATTEMPTS` (`3`), `SEARCH_MIN_SIMILARITY` (`0.25`),
      `SEARCH_PAGE_SIZE_MAX` (`100`), each with a local default; add a
      `BandThresholds` value object with validation `possible < recommended`
    - Done 2026-11-11. pgvector 0.5.1 (MIT). The three new kinds are validated in
      `Settings` itself, so an unknown value fails at startup before any factory
      exists; `EMBEDDING_CLIENT_KIND` accepts only `local` until infra-baseline
      adds `bedrock`, like `MODEL_CLIENT_KIND`. Band rule is
      `0 <= possible < recommended <= 100`.
    - _Requirements: 1.2, 8.5, 8.6_
  - [x] 2.2 Document every key in `.env.example`
    - Add the keys above with their local defaults and one-line comments to
      `backend/services/ai-matching-service/.env.example`; no secret values
    - _Requirements: 8.5_
  - [x] 2.3 Config tests
    - Extend `tests/core/test_config.py`: defaults load with no env; invalid band
      ordering and unknown kinds are rejected at startup with messages naming the
      supported values
    - _Requirements: 8.5, 8.6_

- [x] 3. ai-matching-service: models and the `0004_matching` migration (planned as `0003_matching`)
  - [x] 3.1 Define the matching models
    - Create `app/models/candidate_snapshot.py` (`CandidateSnapshot`: `record_id`
      PK, `account_identifier` indexed, `lifecycle_state`, `eligible`,
      `facts_version_id`, `profile` JSONB without contact fields, `facts` JSONB,
      `skills` ARRAY(Text) with GIN index, `location_norm`, `years_experience`,
      `search_text`, generated `search_tsv` tsvector ('simple') with GIN index,
      `embedding` `Vector(EMBEDDING_DIMENSION)`, `notes_fingerprint`,
      `synced_at`), `app/models/job_snapshot.py` (`JobSnapshot`),
      `app/models/match_result.py` (`MatchResult` with `UniqueConstraint(record_id,
      job_id)`, `CHECK score BETWEEN 0 AND 100`, `Band` enum, `explanation` and
      `components` JSONB, input identifiers, `stale`, `failure_count`),
      `app/models/cv_guidance.py` (`CvGuidance`), `app/models/shortlist.py`
      (`JobShortlist`, `OverrideLog` append-only), `app/models/match_task.py`
      (`MatchTask` with the partial unique index on pending tasks),
      `app/models/model_invocation.py` (`ModelInvocation`); export all from
      `app/models/__init__.py`
    - Done 2026-11-11. Enums and the three native enum types live in
      `app/models/matching_enums.py`, with `EMBEDDING_COLUMN_DIMENSION = 1024`: the
      vector columns have a fixed width, so the `EMBEDDING_DIMENSION` setting must
      equal it (task 6 enforces this when it builds the embedding client).
      `MatchTaskKind` also has `timeline_retry` (design error table). Both
      nullable-target uniques (`cv_guidance`, pending `match_task`) are
      NULLS NOT DISTINCT. No foreign keys on the matching tables.
    - _Requirements: 1.1, 1.2, 4.3, 4.5, 7.4, 7.6, 7.7, 8.4, NFR 2.1, NFR 2.2_
  - [x] 3.2 Generate and hand-review the Alembic revision
    - `uv run alembic revision --autogenerate -m "matching snapshots, results, shortlist"`;
      review the vector column (import `pgvector.sqlalchemy`), the generated
      tsvector column, the GIN indexes, the partial unique index and the CHECK;
      `uv run alembic upgrade head` against the compose database
    - Done 2026-11-11 with two deviations. The revision is `0004_matching` after
      `0003_erased_cv_versions`, which spec 6 added to this service. It was
      written by hand from the models' rendered DDL, not autogenerated, and
      `upgrade head` could not be run when it was written (no PostgreSQL on the
      machine). A test compares the revision's offline SQL with the models
      statement by statement (3.3). Later the same day it was applied to a local
      PostgreSQL 17 with pgvector: `upgrade head` succeeds, `alembic check` finds
      no difference from the models, downgrade and re-upgrade work.
    - _Requirements: 7.4, 7.8_
  - [x] 3.3 Migration test
    - Extend `tests/alembic/test_migrations.py`: offline SQL render includes
      `0003`, creates no `EXTENSION`; integration upgrade head succeeds and the
      `candidate_snapshot.embedding` column has type `vector`
    - Done 2026-11-11. Offline tests: single head `0004_matching`, no `EXTENSION`,
      every table, index and enum type of the revision equals the models' DDL,
      the vector, generated tsvector, GIN, CHECK and NULLS NOT DISTINCT parts
      render as designed, downgrade drops everything. The marked integration
      tests (head is `0004_matching`; `embedding` is `vector`, `search_tsv` is
      generated) pass against a local database (see Notes).
    - _Requirements: 7.8, 8.2_

- [x] 4. ai-matching-service: identity client and request auth
  - [x] 4.1 Session resolution and role dependencies
    - Create `app/services/session.py` (`Role`, `Session`), `app/clients/identity.py`
      (`IdentityClient` Protocol, `HttpIdentityClient` calling `GET /auth/me` with
      timeout and fixed error strings, mirroring candidate-service), and extend
      `app/api/deps.py` with `get_identity_client`, `get_current_session`,
      `require_role`, `require_internal_key`; add `app/services/errors.py`
      (`AuthenticationRequired`, `Forbidden`, `NotFound`, `DependencyUnavailable`,
      `BelowThresholdConfirmation`) and an exception handler producing the spec-2
      error envelope in `app/main.py`
    - Done 2026-11-11. The envelope handler lives in `app/api/errors.py`
      (`register_error_handlers`, called from `app/main.py`) with the schema in
      `app/schemas/errors.py`. It maps only `ServiceError`: the existing parse and
      erasure routes keep FastAPI's default error bodies, because
      candidate-service's typed client is written against them.
      `BelowThresholdConfirmation` is 409 and carries `detail {score, band}`.
    - _Requirements: 3.6, 3.8, 5.10, NFR 1.1_
  - [x] 4.2 Tests
    - Unit: 401 before 403 ordering, unrecognised role → 403, error strings never
      contain the base URL; fake identity client in `tests/fakes.py`
    - Done 2026-11-11. `tests/clients/test_identity.py` (contract stub and fault
      fixtures) and `tests/api/test_auth_deps.py`, which mounts the real
      dependencies on a minimal app because the matching routers arrive in task
      15. Also covered: the internal key guard, a user token is not an internal
      credential, and the parse routes' error body is unchanged.
    - _Requirements: 5.10, NFR 1.1_

- [x] 5. ai-matching-service: peer clients for profiles, jobs and notes
  - [x] 5.1 CandidateProfileClient (C1)
    - Create `app/clients/candidate_profiles.py` with `list_profiles(since,
      cursor)` and `get_profile(record_id)` against `/internal/matching/profiles`,
      sending `X-Internal-Key`; typed `EligibleProfile`/`ProfilePage` models;
      `CandidateServiceUnavailableError` on failure
    - Done 2026-11-11. 404 on the single lookup returns `None`. A rejected key
      (401) is logged as a configuration fault and raised as unavailable. The
      models declare no contact field, so one sent by mistake is dropped.
    - _Requirements: 5.9, 7.1_
  - [x] 5.2 JobClient with http and fixture implementations (C4)
    - Create `app/clients/jobs.py` with `JobRead`, `JobPage`, `JobClient`
      Protocol, `HttpJobClient` (`GET /jobs?status=Open...`, `GET /jobs/{id}`) and
      `FixtureJobClient` reading `JOB_FIXTURE_PATH`; `build_job_client(settings)`
      rejects unknown kinds; add `app/fixtures/jobs.json` with at least six
      invented jobs (junior and mid, EN/AR/HE titles, required and nice-to-have
      skills)
    - Done 2026-11-11. The fixture holds eight invented jobs (seven Open, one
      Closed), every company name marked "(invented)", titles in English, Arabic
      and Hebrew. A relative `JOB_FIXTURE_PATH` resolves from the service root,
      not the working directory. `HttpJobClient` reuses
      `CANDIDATE_CLIENT_TIMEOUT_SECONDS`; no separate job timeout key was added.
    - _Requirements: 1.3, 8.1, 8.2, 8.6, 8.8_
  - [x] 5.3 NotesClient with http and none implementations (C2)
    - Create `app/clients/notes.py` with `NotesRead(record_id, notes, fingerprint)`
      as the only notes type in the service, `HttpNotesClient` and `NoNotesClient`
      (empty, fingerprint `"none"`); `build_notes_client(settings)`.
      `HttpNotesClient` calls spec 6's
      `GET /internal/candidates/{record_id}/ai-notes` with `X-Internal-Credential`
      and computes the fingerprint (sha256 of the sorted `(note_id, updated_at)`
      pairs). Add the setting `INTERNAL_AI_NOTES_TOKEN` (no code default,
      documented in `.env.example`); `NOTES_SOURCE_KIND=http` without it fails
      startup naming the key
    - Done 2026-11-11. An answer whose `record_id` differs from the one asked for
      is refused. 401 and 403 from the owner are logged as a configuration fault.
      `.env.example` carries the same local placeholder as candidate-service.
    - _Requirements: 6.1, 6.3, 8.1, 8.6_
  - [x] 5.4 Timeline event on the existing candidate client (C6)
    - Extend `app/clients/candidate.py` with `post_timeline_event(event)` sending
      the internal key; `TimelineEventOut` schema; retries as `report_status`
    - Done 2026-11-11. `HttpStatusCallbackClient` takes an optional `internal_key`
      (passed from `INTERNAL_SERVICE_KEY` in `app/main.py`) and sends it only on
      this route, never on the parse callbacks. Transport errors and 5xx are
      retried; 401 is a configuration fault; any other 4xx raises
      `TimelineEventRejectedError` without retry.
    - _Requirements: 4.5, NFR 2.1_
  - [x] 5.5 Contract tests
    - `tests/clients/`: each client against a stub transport implementing the
      contract plus timeout / 5xx / connection-refused fixtures; fixture job file
      validates against `JobRead`; `NoNotesClient` returns the `none` fingerprint
    - Done 2026-11-11. Beyond the stubs, the three candidate-facing clients were
      run once against a real candidate-service on a local database (a seeded
      record with one AI-usable and one human-only note): C1 item and list
      parse, null facts before confirmation, no contact data; C2 returns only
      the AI-usable note; C6 delivered twice writes one timeline entry; wrong
      key or credential is refused. 15 of 15 checks passed. `HttpJobClient` has
      no real peer yet (spec 7).
    - _Requirements: 8.2, 8.3_

- [x] 6. ai-matching-service: skill normalisation and local embeddings
  - [x] 6.1 SkillNormalizer and vocabulary
    - Create `app/data/skills.json` (canonical token → aliases in EN/AR/HE,
      e.g. `kubernetes: [k8s, كوبرنيتس, קוברנטיס]`) and `app/data/cities.json`;
      create `app/services/skills.py` with `normalize(term)`, `find_skills(fields,
      free_text) -> list[SkillEvidence]` (whole-word, case-insensitive, strength
      `listed` / `context` / `academic` by the field it was found in), and
      `normalize_location`
    - Done 2026-11-11. 62 skills and 28 cities. Matching folds case, diacritics,
      niqqud and letter variants, and accepts the one-letter particles Hebrew and
      Arabic attach to a word ("בפייתון", "بالبايثون"). Where two skills overlap
      the longer wins ("react native" over "react"). Tokens listed as `ambiguous`
      in `skills.json` ("go", "c", "r", ...) count by their bare name only in a
      field that lists skills, never in free text. Snippets are cut from the
      original text.
    - _Requirements: 2.6, 1.7, 1.8, 5.5_
  - [x] 6.2 Embedding_Client_Interface
    - Create `app/services/embeddings.py` with `EmbeddingClient` Protocol,
      `LocalEmbeddingClient` (deterministic hashed character n-gram vectors,
      L2-normalised, padded to `EMBEDDING_DIMENSION`, pure Python, no network) and
      `build_embedding_client(settings)` (`local` only; `bedrock` is a future
      switch); `cosine(a, b)` helper
    - Done 2026-11-11. Hashing uses `zlib.crc32`, so vectors are identical across
      processes and machines. The factory also refuses an `EMBEDDING_DIMENSION`
      that differs from the stored vector width (1024). The local vectors are
      lexical: they rank shared wording, in any script; cross-language
      equivalence stays with the SkillNormalizer.
    - _Requirements: 8.1, 8.2, 8.3, 8.6_
  - [x] 6.3 Tests
    - Unit: aliases and three scripts normalise to one token; whole-word
      boundaries (`c` vs `c++`); local embedding is deterministic, fixed-length
      and ranks a paraphrase above an unrelated text
    - Done 2026-11-11. Also property tests (hypothesis): `normalize` is total and
      returns only vocabulary tokens, folding is idempotent, every evidence item
      names a real field, vectors are fixed-length with norm 0 or 1, cosine is
      symmetric and bounded. The idempotence property found and fixed one edge
      case (a character that folds to a space).
    - _Requirements: 2.6, 8.2_

- [x] 7. ai-matching-service: deterministic scorer
  - [x] 7.1 MatchScorer
    - Create `app/services/scorer.py` with `ScoreBreakdown`, `Strength`, `Gap`,
      `Uncertainty`, `EvidenceRef`, `band_for(score, thresholds)` and
      `score(candidate, job, notes, thresholds)`: required coverage 55, nice-to-have
      15, semantic similarity 15, education/project evidence 15; a requirement
      with `context`/`academic` evidence is a Strength, with `listed` only an
      Uncertainty, absent a Gap with severity by requirement type; years never
      subtract; clamp to 0–100; pure and deterministic
    - Done 2026-11-13. Choices the task left open, all in the module docstring:
      a listed-only skill earns 0.75 of a skill's credit, so with the default
      bands a profile that only lists skills tops out at 68 (Possible_Fit) and
      can never be Recommended; the education/project component (15) is the
      share of Required_Skills shown in practice (work, study, project,
      volunteering or an AI-usable note); years of experience are not an input
      at all; an empty requirement list counts as fully covered; a requirement
      outside the vocabulary is matched as a whole word in the candidate's
      texts. Evidence comes from confirmed facts, the profile's `key_skills`,
      `summary` and `desired_title`, and AI-usable notes; name and location are
      never evidence. The breakdown's lists are tuples.
    - _Requirements: 1.1, 1.2, 1.3, 1.5, 1.6, 1.7, 1.8, 1.11, 2.1_
  - [x] 7.2 Scorer tests
    - Unit: band boundaries 49/50/69/70 with default and custom thresholds;
      required gap vs nice-to-have gap; listed-only → Uncertainty; academic
      evidence → Strength. Property (Hypothesis, ≥ 100 examples, tagged P1–P4):
      range, determinism, every required skill in exactly one list, years never
      lower the score
    - Done 2026-11-13. 32 tests; the four properties run 200 examples each and
      also assert that every Strength and Uncertainty cites a fact, profile
      field or note that exists in the input (2.1). Also covered: a skill in
      another script is not a Gap (2.6), scoring mutates nothing (2.3, 2.4).
    - _Requirements: 1.1, 1.2, 1.5, 1.6, 1.7, 1.8, 1.11_

- [x] 8. ai-matching-service: Model_Client_Interface extension and grounding
  - [x] 8.1 Extend ModelClient and the stub
    - In `app/services/model_client.py` add `explain(breakdown, language) ->
      ExplanationDraft`, `guide(profile, gaps, language) -> list[GuidanceDraft]`,
      `parse_query(query) -> QueryIntent` to the Protocol; implement them in
      `StubModelClient`: template sentences from `app/data/templates/{en,ar,he}.json`
      (reason ≤ 3 sentences), rule-based guidance drafts, and a rule-based query
      parser (list-intent words in EN/AR/HE, skills and cities via
      `SkillNormalizer`, job reference by title substring); the query is a data
      field of the structured input, never concatenated into instructions
    - Done 2026-11-13. `parse_query` also takes `jobs: Sequence[JobRef]` (id and
      title) as data, because a job can only be recognised by title if the
      titles are given. `ProfileFacts` has no field for notes. `Strength` and
      `Uncertainty` gained `severity` (required or nice-to-have) so the summary
      sentence can count required skills. "Everyone ..." is a `list` question
      only when the query names a skill or a city to list by.
    - _Requirements: 1.4, 2.5, 3.3, 5.5, 5.8, 8.1, 8.2_
  - [x] 8.2 Grounding
    - Create `app/services/grounding.py` with `ground_explanation(draft,
      breakdown) -> Explanation` (drops items whose `evidence_key` is not in the
      breakdown, and any item naming a skill/employer/date/number absent from the
      input strings; trims the reason to three sentences) and
      `ground_guidance(drafts, profile, gaps) -> list[GuidanceItem]` (≤ 7,
      each with `why` and an evidence reference or a gap reference)
    - Done 2026-11-13. The explanation's lists are always the scorer's, complete:
      the draft can reorder them but cannot add, change or hide an item, so a
      missing Required_Skill is always listed (1.5). A reason sentence or a tip
      is dropped when it names a vocabulary skill, a number, or a name-like
      Latin token (capitalised or all capitals) that the input does not
      contain; a capitalised first word passes only if it is an ordinary
      opening word. A tip may also refer to a missing profile section, a third
      kind of reference next to a gap and a cited field. The check is a
      heuristic that can only remove text: it cannot recognise a name written
      in lower case or in Arabic or Hebrew script.
    - _Requirements: 2.1, 2.2, 2.3, 3.3_
  - [x] 8.3 Model invocation logging
    - Create `app/services/invocations.py`: an async wrapper recording
      `ModelInvocation(purpose, input_ids, duration_ms, outcome)` around every
      `ModelClient`/`EmbeddingClient` call; `input_ids` carries identifiers and a
      query hash only; the wrapper accepts notes only as a `NotesRead` produced by
      `NotesClient` and rejects (raises and records an `outcome=rejected_input`
      row) any call that passes raw note text or an unknown notes type
    - Done 2026-11-13. `LoggedModelClient` returns grounded results, so grounding
      cannot be skipped by a caller; it falls back to the template reason when
      every proposed sentence is dropped. `explain` also rejects notes of another
      candidate and a breakdown citing a note that is not in the given
      `NotesRead`; `guide` rejects any note evidence, because guidance is
      Candidate-facing. `input_ids` accepts only `record_id`, `job_id`,
      `query_hash`, `language` and `count`. A failure to write the log is logged
      and never raised. Purposes recorded: `explain`, `guide`, `parse_query`,
      `embed`.
    - _Requirements: 8.4, 6.6_
  - [x] 8.4 Tests
    - Unit: stub explain/guide/parse_query in three languages; instruction-like
      query text yields a plain intent; grounding drops ungrounded items and keeps
      grounded ones; invocation log holds no personal data; passing raw note
      text into a model input is rejected and recorded. Property P5: any draft,
      after grounding, cites only input evidence keys
    - Done 2026-11-13. 111 tests in three files. P5 (200 examples) found a real
      hole, fixed: an employer name as the first word of a sentence passed the
      name check. A test also showed the check dropping the stub's own tips over
      the word "CV"; words of our own templates are now admitted as name-like
      tokens, never as skills or numbers.
    - _Requirements: 2.1, 2.2, 2.5, 5.8, 8.4, 6.6_

- [x] 9. ai-matching-service: snapshot synchronisation
  - [x] 9.1 SnapshotSync
    - Create `app/services/snapshot.py` with `sync_candidate`, `sync_candidates`,
      `sync_job`, `sync_jobs`, `mark_stale_for_candidate`, `mark_stale_for_job`:
      build `eligible` (not Declined and `facts_version_id` present), normalised
      `skills`, `location_norm`, `search_text` (profile + facts + ai-usable note
      texts), embedding, `notes_fingerprint`; when `facts_version_id`, `job.version`
      or the notes fingerprint changes, mark dependent `MatchResult`/`CvGuidance`
      rows Stale
    - Done 2026-11-13. What a snapshot may hold is decided by two pure functions,
      `build_candidate(profile, notes)` and `build_job(job)`; `SnapshotSync` only
      embeds, upserts (`INSERT ... ON CONFLICT`) and marks Stale. Contact details
      are filtered again here, by fact name and by value (a value that is an
      email, a phone number or a link), as the second layer after C1. Results
      also go Stale when a candidate's eligibility flips or a job's status
      changes. Behaviour the design did not state: a record the owner no longer
      returns (unknown, not current or erased) has its snapshot, match results
      and guidance deleted; a job the source no longer has is stored as Closed;
      a full job sync re-reads every job stored as Open that the source did not
      list. Embeddings are requested through the logged client's interface.
    - _Requirements: 1.3, 4.3, 5.9, 6.3, 6.4, 7.4, 7.5_
  - [x] 9.2 Tests
    - Unit with fake clients: eligibility rules; contact fields never land in the
      snapshot; fingerprint change marks results Stale. Property P6: a human-only
      text injected into the fake candidate-service (outside C2) never appears in
      `search_text`, `facts`, `profile`, the embedding input or any recorded model
      input
    - Done 2026-11-13. `tests/services/test_snapshot_values.py` (30 tests, no
      database, with P6 over 100 examples through the fake owner, the builders,
      the scorer and the logged model) and `tests/services/test_snapshot_sync.py`
      (18 tests against a real database). P6 proves that this service has no
      path to a human-only note; it cannot prove that the owner never serves one
      through C2, which is spec 6's guarantee (separate tables).
    - _Requirements: 4.3, 5.9, 6.1, 6.2, 6.4, 6.5, NFR 1.3_

- [x] 10. ai-matching-service: MatchService
  - [x] 10.1 Compute and read paths
    - Create `app/services/matching.py` with `compute(record_id, job_id)`
      (scorer → explain → ground → persist with input identifiers, `stale=False`;
      skip when the stored identifiers already equal the inputs; a job that is not
      Open does not get a new result), `get_self`, `list_self` (Approved_Active
      only, open jobs only, own `account_identifier`), `ranking(job_id, band)`
      (eligible only, ordered by Band then score desc), `request_recompute`
    - Done 2026-11-13. Decisions the task left open:
      (a) Two explanations are stored per result. The HL_Admin's uses everything
      the score used. The Candidate's is built as if no note existed: its lists
      come only from the candidate's own profile and confirmed facts, so a skill
      that only a note shows is a Gap in the Candidate's view; score and Band
      are the same in both. This is how 3.7 and 6.3 are met.
      (b) The reason is worded in all three languages at compute time and stored
      as `reasons {en, ar, he}`, so a read never calls the model (2.5, 7.3). The
      stored `explanation` JSON is `{reasons, strengths, gaps, uncertainties,
      self: {...}}`, not the single `reason` the design sketched.
      (c) `compute` returns None when there is nothing to score (ineligible
      candidate, job not Open) and raises `SnapshotOutOfDate` when the notes
      read now differ from the snapshot's.
      (d) `list_self` returns `NotConfirmed` or a list; it is empty while the
      candidate is not Approved_Active. A job that closed still answers
      `get_self` with its last result marked Stale.
      (e) Added `candidate_matches` (the admin record page of frontend 18.1) and
      `mark_failed` (for the worker, 7.6). `request_recompute` marks the results
      Stale and hands the work to a `TaskEnqueuer`, which task 14 provides.
      (f) Roles are checked again inside the service, not only on the router.
    - _Requirements: 1.1, 1.4, 1.9, 1.10, 1.11, 2.4, 3.1, 3.6, 3.7, 3.8, 4.1, 4.2, 4.3, 4.8, 7.3, 7.7_
  - [x] 10.2 Schemas
    - Create `app/schemas/matching.py` with the self and admin shapes from the
      design (`MatchSelf`, `MatchAdmin`, `ExplanationSelf`, `ExplanationAdmin`,
      `NotConfirmedOut`, `JobSummaryOut`, `BandOut`); self shapes carry no
      components, notes, other record ids or ranking position
    - Done 2026-11-13. `StrengthOut` and `UncertaintyOut` also carry `severity`.
      `BandOut` is the `Band` enum. `is_self_safe(payload)` checks a serialised
      Candidate-facing payload for admin-only fields; the routers of task 15
      should apply it before responding.
    - _Requirements: 3.7, 6.3, NFR 1.2, NFR 1.3_
  - [x] 10.3 Tests
    - Unit: ordering, band filter, not-confirmed path, lifecycle gate, own-record
      rule → not found, no recompute on equal identifiers. Integration: compute
      persists one row per pair; a counting fake model asserts zero invocations on
      reads
    - Done 2026-11-13. `tests/schemas/test_matching_schemas.py` (13 tests, no
      database) and `tests/services/test_matching_service.py` (28 tests against a
      real database). MatchService reads and writes the database in every path,
      so its behaviour is covered by the database tests, which CI skips.
    - _Requirements: 1.9, 1.10, 3.1, 3.6, 3.8, 4.1, 4.3, 7.3, 7.7_

- [x] 11. ai-matching-service: GuidanceService
  - [x] 11.1 Guidance computation and reads
    - Create `app/services/guidance.py` with `compute(record_id, job_id | None)`
      (candidates from required gaps of the target job or the most frequent
      required skills across open jobs, missing profile sections, listed-only
      skills → `model.guide` → `ground_guidance` → ≤ 7 items) and `get_self`
      (not-confirmed path, own-record rule); schemas `CvGuidanceSelf`,
      `GuidanceItemOut`
    - Done 2026-11-13. Decisions the task left open:
      (a) Guidance is built without notes, from the candidate's own snapshot
      only. For a job, the gaps come from scoring the candidate against it with
      no notes, so a skill only an admin's note shows is still a gap to close in
      the CV.
      (b) The general guidance names at most three required skills, the ones
      the most open jobs ask for and the candidate does not show.
      (c) A missing education, projects or experience section is suggested only
      when the confirmed facts describe more than a name and a list of skills.
      The stub extraction returns nothing else, and from that alone one cannot
      tell whether the CV has those sections. A missing summary is always known.
      (d) Tips are worded in all three languages at compute time and stored as
      `items: [{language, items}]`; a read never calls the model.
      (e) `get_self` answers with no items, marked Stale, when the guidance has
      not been computed yet; job guidance needs Approved_Active, like job
      scores; general guidance does not. A Declined record gets none.
      (f) `mark_general_stale()` exists for the worker: general guidance depends
      on what open jobs ask for, which no input identifier captures.
      `scorer.evidence_by_skill` was added for this service.
    - _Requirements: 3.3, 3.4, 3.5, 3.6, 2.2_
  - [x] 11.2 Tests
    - Unit: ≤ 7 items each with `why`; job-specific guidance leads with that job's
      required gaps; not-confirmed returns `NotConfirmedOut`; another candidate's
      guidance → not found
    - Done 2026-11-13. `tests/services/test_guidance_values.py` (14 tests, no
      database) and `tests/services/test_guidance_service.py` (20 tests against a
      real database). "Another candidate's guidance" cannot be asked for at all:
      the read takes no record id, only the caller's session, so the test shows
      that a candidate with nothing computed gets an empty answer while another
      candidate's guidance for the same job exists.
    - _Requirements: 3.3, 3.4, 3.5, 3.6_

- [x] 12. ai-matching-service: SearchService
  - [x] 12.1 Filters, list intent, rank intent
    - Create `app/services/search.py` with `search(filters, query, page)`: SQL
      predicates over `candidate_snapshot` (eligible only) for Filters; for a
      query obtain `QueryIntent` via the model client; `list` intent → exhaustive
      `skills @> ...` / `location_norm` query; `rank` intent → reciprocal-rank
      fusion of `ts_rank(search_tsv)` and `embedding <=> query_embedding` top-50
      each, or Match_Result order when a job is referenced (with `job_band`);
      keep a hit only with a lexical/skill match or similarity ≥
      `SEARCH_MIN_SIMILARITY`; build `SearchExplanation` (matched filters, matched
      facts with Evidence); `no_match=True` when nothing qualifies; schemas
      `SearchIn` (query ≤ 500 chars), `SearchResultPageOut`
    - Done 2026-11-13. Decisions the task left open:
      (a) `available` has no data behind it in the spec. It is read as
      "Approved_Active": yes means active and not placed, no means any other
      state. This needs the product owner's confirmation.
      (b) `education` and a skill outside the vocabulary are matched as words in
      the searchable text; a location that is not a known city is matched as a
      substring of the profile's location.
      (c) A city named in the question is a hard condition for both `list` and
      `rank`; skills named in a `rank` question are soft, they keep a hit but do
      not exclude others.
      (d) The canonical skill and city tokens are appended to the snapshot's
      `search_text` (a change to task 9's `build_candidate`), so "kubernetes"
      finds a profile that says "k8s" or writes it in Hebrew or Arabic.
      (e) Question words and other stopwords in three languages are removed
      before the full-text search; the remaining words are passed quoted to
      `websearch_to_tsquery`, never as query syntax.
      (f) With a job named: a `rank` question returns only candidates that have
      a result for it; a `list` question keeps everyone who qualifies, scored
      ones first.
      (g) A skill that only an AI-usable note shows is cited from the note;
      search is HL_Admin-only.
      (h) No Filters and no query lists every eligible candidate.
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.8, 5.9, 7.8_
  - [x] 12.2 Tests
    - Integration (DB): filters exact set; list intent returns every matching
      eligible snapshot and none other (property P7 over seeded data); rank intent
      with job reference uses match scores; no-match path; a query whose words
      exist only in a human-only text (seeded outside C2) returns nothing;
      1,000 seeded snapshots answer within 5 s
    - Done 2026-11-13. `tests/services/test_search_values.py` (22 tests, no
      database) and `tests/services/test_search_service.py` (19 tests against a
      real database). P7 is checked over 40 seeded candidates for every skill,
      every skill and city pair and three skill pairs, not with Hypothesis. The
      1,000-candidate test (rank, list and filter) takes well under a second on
      the development laptop. Also covered: hostile and instruction-like
      queries, and a question in Hebrew or Arabic finding profiles in English.
    - _Requirements: 5.1, 5.3, 5.4, 5.7, 6.2, 7.8_

- [x] 13. ai-matching-service: ShortlistService (Recommendation_Action)
  - [x] 13.1 Recommend with the below-threshold gate
    - Create `app/services/shortlist.py` with `recommend(session, job_id,
      record_id, confirm_below_threshold)`: Band below Recommended and no
      confirmation → raise `BelowThresholdConfirmation(score, band)`; otherwise
      insert `JobShortlist` and, when below threshold, `OverrideLog` in one
      transaction, then `post_timeline_event` (failure → enqueue
      `MatchTask(kind=timeline_retry)`); `list_for_job`; schemas `ShortlistIn`,
      `ShortlistEntryOut`, `BelowThresholdOut`
    - Done 2026-11-14. Decisions the task left open:
      (a) Recommending a candidate who is already on the job's shortlist returns
      the existing entry and writes nothing more: one entry, one override, one
      timeline event per pair, whoever repeats it.
      (b) The Band is the stored one, also when the result is Stale.
      (c) A pair with no stored result, or a candidate who is not eligible, is
      NotFound: there is no score to name in the confirmation.
      (d) A C6 delivery that fails keeps the shortlist entry and the override
      and schedules `timeline_retry`; one the owner refuses (4xx) is logged and
      not retried. `redeliver_override` is the worker's entry point for the
      retry and reuses the override id as the idempotency key.
      (e) `ShortlistEntry` carries `override`; `list_for_job` takes the session
      and is HL_Admin only.
    - _Requirements: 4.4, 4.5, 4.6, 4.7, NFR 2.1_
  - [x] 13.2 Tests
    - Unit and integration: 409 payload carries score and band and writes
      nothing; confirmation writes shortlist + override log and posts C6 with the
      override id as idempotency key; Recommended band needs no confirmation and
      writes no override; no path changes a candidate or application state
    - Done 2026-11-14. `tests/schemas/test_shortlist_schemas.py` (6 tests, no
      database, including the 409 body as the frontend reads it) and
      `tests/services/test_shortlist_service.py` (14 tests against a real
      database).
    - _Requirements: 4.4, 4.5, 4.6, 4.7_

- [x] 14. ai-matching-service: MatchWorker and Reconciler
  - [x] 14.1 Task processing
    - Create `app/worker/match_worker.py` (`MatchWorker.handle(task_id)`:
      `candidate_changed` → sync candidate, compute every open job pair and
      guidance; `job_changed` → sync job, compute every eligible candidate;
      `pair`; `timeline_retry`; bounded by `MATCH_MAX_ATTEMPTS`, last good result
      kept Stale on failure, `failure_count` incremented) and
      `app/services/tasks.py` (`MatchTaskService.enqueue(kind, record_id,
      job_id)` idempotent on the pending-task index, using the existing `JobQueue`)
    - Done 2026-11-14. Decisions the task left open:
      (a) `MatchTaskService.enqueue` is the `TaskEnqueuer` that `MatchService`
      and `ShortlistService` already call; `schedule` is the same and returns
      the task id, or None when a task for the target is already pending. Also
      `claim` (queued tasks only, counts the attempt), `finish` and
      `requeue_pending`.
      (b) The worker gets its own queue instance: `JobQueue.start` takes one
      handler, so parse jobs and match tasks cannot share one.
      (c) One failing pair does not stop the others of the task. The failed pair
      is marked Stale with `failure_count + 1`, the rest is computed, and the
      task is then retried; the retry repeats only what failed (7.7).
      (d) A retry is sent again after a delay (30 s times the attempt number)
      instead of at once, so three attempts do not all hit a provider that is
      still down. After `MATCH_MAX_ATTEMPTS` the task is `failed`.
      (e) `job_changed` refreshes every general guidance only when the job's
      version or status really changed; a recompute an HL_Admin asked for
      leaves guidance alone.
      (f) `MatchService.rollback` was added so the worker can abandon a
      half-done computation before it records the failure.
    - _Requirements: 7.1, 7.2, 7.5, 7.6, 7.7_
  - [x] 14.2 Reconciler
    - Create `app/worker/reconciler.py` (`run_once`: pull C1 and C4 with `since`
      = last run, enqueue tasks for changed identifiers; `start`/`stop` with
      `MATCH_RECONCILE_INTERVAL_SECONDS`, `0` disables)
    - Done 2026-11-14. The reconciler only schedules; the worker refreshes and
      computes. Beyond the task text:
      (a) The first pass and every 12th are full passes (everything is compared,
      not only what changed since); `since` reaches 60 s before the last pass.
      (b) Every pass re-sends the tasks still waiting, which is what brings the
      in-memory queue back after a restart.
      (c) AI-usable notes have no change event. Each pass compares the notes
      fingerprint of the snapshots that hold notes; a full pass compares all.
      So a candidate's first AI-usable note reaches the score within an hour at
      the default cadence, a later edit within five minutes, and at once when
      an HL_Admin asks for a recompute.
      (d) A full pass schedules the records and open jobs the owner no longer
      lists (the worker then removes or closes them) and the Stale results that
      nothing is scheduled to replace, except pairs that already failed
      `MATCH_MAX_ATTEMPTS` times.
      (e) A pass that fails (an owner is down) does not move `since`; the loop
      keeps running.
    - _Requirements: 7.1, 7.2, 7.5_
  - [x] 14.3 Tests
    - Integration: event → task → results computed and previous ones Stale during
      recompute; job edit recomputes all pairs; unchanged inputs produce no second
      compute; failing model → Stale kept, retries bounded; reconcile heals a
      missed event
    - Done 2026-11-14. `tests/services/test_tasks.py` (7),
      `tests/worker/test_match_worker.py` (17), `tests/worker/test_reconciler.py`
      (9), all against a real database, and `tests/worker/test_reconciler_loop.py`
      (3, no database). ai-matching-service: 479 passed / 153 skipped without a
      database, 631 passed / 1 skipped with it; `alembic check` clean.
    - _Requirements: 7.1, 7.2, 7.5, 7.6, 7.7_

- [x] 15. ai-matching-service: routers and wiring
  - [x] 15.1 User-facing and internal routers
    - Create `app/api/matches.py` (`GET /matches/me`, `GET /matches/me/jobs/{job_id}`),
      `app/api/guidance.py` (`GET /guidance/me`, `GET /guidance/me/jobs/{job_id}`),
      `app/api/admin_matching.py` (`GET /admin/jobs/{job_id}/ranking`,
      `POST /admin/jobs/{job_id}/ranking/recompute` 202, `POST/GET
      /admin/jobs/{job_id}/shortlist`, `POST /admin/search`,
      `GET /admin/candidates/{record_id}/matches`), `app/api/internal_events.py`
      (`POST /internal/profile-events`, `POST /internal/job-events`, 202, behind
      `require_internal_key`); role dependencies at the router; include all in
      `app/api/router.py`
    - Done 2026-11-14. Decisions the task left open:
      (a) Language: the answer language is `?lang=`, else the first supported
      language of `Accept-Language`, else English. The frontend does not send
      `lang` yet; a Candidate whose browser is not set to their UI language gets
      English until it does (frontend follow-up for spec 11 or Tasneem).
      (b) `POST /admin/jobs/{id}/shortlist` answers 201 with the entry, also on
      a repeat, which returns the existing entry and writes nothing more.
      `POST .../ranking/recompute` answers 202 `{accepted, marked}`.
      (c) Search is in `admin_matching.py`, as the task says; the design sketch
      named a separate `search.py`.
      (d) 422 uses the error envelope with `field` on the matching routes only
      (design: "422 naming the field"). The parse and erasure routes keep
      FastAPI's default body, which candidate-service's client reads.
      (e) Every Candidate payload goes through `self_checked`, the last
      `is_self_safe` check; a failure is a server error, never a response.
      (f) `POST /internal/profile-events` and `/job-events` only schedule a
      task and answer `{accepted: true}` at once; a pending task for the same
      target is reused. Their bodies carry identifiers only.
    - _Requirements: 3.1, 3.5, 4.1, 4.2, 4.4, 4.8, 5.10, 7.1, 7.2_
  - [x] 15.2 Application wiring
    - In `app/main.py` build the identity, profile, job, notes and embedding
      clients, the `MatchWorker` and `Reconciler`, register them in the lifespan
      next to `ParseWorker`, and expose services through `app/api/deps.py`
      factories (`get_match_service`, `get_guidance_service`, `get_search_service`,
      `get_shortlist_service`, `get_task_service`)
    - Done 2026-11-14. Decisions the task left open:
      (a) `app/wiring.py` holds `MatchingPeers` (the guarded model and embedding
      clients, the notes, job and profile clients, candidate-service's client
      and the match queue) and one factory per service. The routers (through
      `deps.py`) and the worker use the same factories, so both are configured
      alike.
      (b) The match worker has its own queue; the reconciler starts after both
      queues, and stops first at shutdown. With `MATCH_RECONCILE_INTERVAL_SECONDS`
      `0` there is no periodic pass.
      (c) Every model and embedding call is wrapped in `LoggedModelClient` and
      `LoggedEmbeddingClient`; `ParseWorker` keeps the raw model as before.
      (d) The profile client reuses `INTERNAL_SERVICE_KEY`. No new setting.
    - _Requirements: 8.1, 8.3, 8.6_
  - [x] 15.3 API tests
    - `tests/api/test_matching_api.py`: 401/403/404 matrix for self and admin
      endpoints; self payloads contain no admin-only fields; internal endpoints
      refuse without the key; 202 on events
    - Done 2026-11-14. `tests/api/test_matching_api.py` (65, no database: 401
      and 403 for every role on every route, a guard that fails for any future
      matching route without credentials, 404, 409 and 422 envelopes, Candidate
      payload shapes and the last privacy check, language choice, internal
      events), `tests/api/test_matching_api_db.py` (9: HTTP event, task, worker,
      stored results read by a Candidate and an HL_Admin; a note is quoted to
      the admin only; a candidate sees only their own record; recommendation
      flow; recompute; search) and `tests/api/test_app_wiring.py` (2).
      ai-matching-service: 546 passed / 162 skipped without a database, 707
      passed / 1 skipped with it; `alembic check` clean. The real app was also
      started against the local database: an event with the key became a task,
      the worker synced the fixture job and finished it; without the key the
      answer was 401; a reconcile pass failed cleanly with candidate-service
      down and the loop kept running.
    - _Requirements: 3.6, 3.7, 3.8, 5.10, NFR 1.1, NFR 1.2_

- [x] 16. ai-matching-service: evaluation set
  - [x] 16.1 Eval data and runner
    - Create `tests/evals/matching_eval.json` (≥ 10 invented candidate–job pairs
      with expected Band and expected `required` gaps; ≥ 5 natural-language
      queries with expected result sets, in EN/AR/HE) and
      `tests/evals/test_eval_set.py` running them through the stub model and
      local embeddings, printing a scoreboard and failing on any mismatch
    - Done 2026-11-15. `tests/evals/matching_eval.json` holds 13 invented
      candidates (English, Arabic and Hebrew CVs; one without a confirmed CV, one
      Declined), 7 invented jobs, 14 pairs and 10 questions (8 natural-language
      in English, Arabic and Hebrew, 2 filter-only). `tests/evals/harness.py` runs
      them through the real `build_candidate`, `build_job`, `score`, the stub
      model with `ground_explanation`, the local embeddings and `SearchService`;
      `tests/evals/test_eval_set.py` prints a scoreboard of expected against
      actual and fails with every mismatch listed, not only the first. The pair
      part needs no database and runs in CI (3 + 12 tests); the query part needs
      one (2 tests). Beyond the task text: the set also pins the ceiling of a
      listed-only profile (never Recommended), that years of experience change
      nothing, that a note closes a Gap in the admin view but not in the
      Candidate's, that grounding drops nothing of the stub's wording in any
      language, and that unconfirmed and Declined candidates are never found.
      Checked that it catches a change: setting the listed-only credit to 1.0
      moves p02 to Recommended and the run fails. ai-matching-service: 563
      passed / 164 skipped without a database, 726 passed / 1 skipped with it.
    - Finding, not changed (task 7's decision): a profile that only lists every
      required skill and no nice-to-have scores 48 (Stretch), two points under
      Possible_Fit, because listed-only earns 0.75 of the credit and no
      evidence points. The set's listed-only pair also lists two nice-to-haves
      and scores 58. If listed-only profiles should reach Possible_Fit on the
      required skills alone, the credit or the floor would have to change; that
      needs a decision, then an updated expectation here.
    - _Requirements: 8.7, 8.8, 1.2, 1.5, 5.3_

- [x] 17. Frontend: matching API, hooks and candidate matches page
  - [x] 17.1 API module and hooks
    - Create `frontend/src/lib/matching/matchingApi.ts` (base `/ai`: matches,
      guidance, ranking, recompute, shortlist, search) and
      `frontend/src/lib/matching/useMatching.ts` (TanStack Query hooks; 409
      `below_threshold_confirmation_required` surfaced to the caller)
    - _Requirements: 3.1, 4.4, 5.2_
  - [x] 17.2 CandidateMatchesPage
    - Create `frontend/src/pages/CandidateMatchesPage.tsx` (route
      `/candidate/matches`, Candidate guard in `App.tsx`): open jobs with own
      score, `BandBadge`, expandable `ExplanationList` (reason, strengths, gaps,
      uncertainties), `GuidanceList` panel (general and per job), not-confirmed
      and stale states; no warning tied to the score; i18n keys in `en.json`,
      `ar.json`, `he.json`; RTL-safe layout
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 7.5, NFR 3_
  - [x] 17.3 Tests
    - Vitest: score and band render, explanation lists, not-confirmed state,
      stale note, RTL render with `dir="rtl"`; all strings via `t()`
    - _Requirements: 3.1, 3.5, NFR 3_

- [x] 18. Frontend: admin ranking and search pages
  - [x] 18.1 AdminJobRankingPage
    - Create `frontend/src/pages/AdminJobRankingPage.tsx` (route
      `/admin/jobs/:jobId/ranking`, HL_Admin guard): ordered table, Band filter,
      Stale label with recompute button, "Recommend" action using
      `BelowThresholdDialog` on 409 then confirming; link from
      `AdminCandidateRecordPage` to the candidate's matches
    - _Requirements: 4.1, 4.2, 4.4, 4.5, 4.6, 4.8, NFR 3_
  - [x] 18.2 AdminSearchPage
    - Create `frontend/src/pages/AdminSearchPage.tsx` (route `/admin/search`):
      Filters form (skills, education, location, stage, min years, availability),
      query box (≤ 500 chars), results with `SearchExplanation`, `no_match` state;
      link from `AdminPage`
    - _Requirements: 5.1, 5.2, 5.6, 5.7, NFR 3_
  - [x] 18.3 Tests
    - Vitest: ranking order and band filter; 409 → dialog → confirm → success;
      declined dialog sends nothing; search results and no-match state; RTL render
    - _Requirements: 4.4, 4.6, 5.7, NFR 3_

- [x] 19. Cross-service integration and full-suite verification (no cloud)
  - [x] 19.1 End-to-end local flow with fixtures
    - Add marked `integration` tests exercising: candidate confirm in
      `candidate-service` → C3 → `MatchTask` → snapshot → results for every
      fixture job → `GET /matches/me`; admin ranking, search (filter, list, rank),
      recommend below threshold → 409 → confirm → override log → C6 timeline entry
      visible through the existing admin timeline endpoint; PRD A1 (unconfirmed
      candidate absent from search) and A5 (human-only text never matches); the
      whole suite runs with `JOB_SOURCE_KIND=fixture`, `NOTES_SOURCE_KIND=none`,
      `EMBEDDING_CLIENT_KIND=local`, `MODEL_CLIENT_KIND=stub` and no network to
      any external provider
    - Done 2026-11-15. `tests/integration/cross_service.py` and
      `test_cross_service_flow.py`: a real candidate-service and a real
      ai-matching-service, each its own `uvicorn` process from its own virtual
      environment on its own throwaway database, talking over HTTP; only
      identity-service is a fake. Nothing is overridden. The local providers are
      set as the task lists, and the databases are dropped afterwards (no rows
      left behind, no process left running).
      Flow, in one test: a candidate uploads a CV, ai-matching parses it,
      candidate-service confirms it and posts C3, the worker pulls C1 and scores
      the candidate for all 7 open fixture jobs, the Candidate reads own scores
      (no breakdown) and guidance, the HL_Admin reads ranking, per-candidate
      matches and filter, list and rank search; recommending below the band is 409
      then 201, once only, one override log entry, and one
      `match_override_recommended` on the admin timeline in candidate-service and
      none on the Candidate's own file. Across the boundary it also checks that no
      contact detail is in ai-matching's snapshots (NFR 1.3), that the
      unconfirmed candidate is in no search answer (PRD A1), and that the model
      invocation log holds ids only (8.4).
      Second test (PRD A5): a Human_Only and an AI_Usable note are written in
      candidate-service, the candidate is read again, and neither text is
      searchable or in any ai-matching table (with `NOTES_SOURCE_KIND=none`).
      **Opt-in:** it creates databases, so it runs only with
      `CROSS_SERVICE_ADMIN_URL` set (and `uv` on the PATH); otherwise the 2
      tests are skipped, as in CI. Run locally against the cluster of
      `hasoub-local-postgres.sh`: 2 passed in 14 s. ai-matching-service: 563
      passed / 166 skipped without a database, 726 passed / 3 skipped with
      `DATABASE_URL`.
    - _Requirements: 4.5, 5.9, 6.2, 7.1, 8.2, 8.3_
  - [x] 19.2 Roadmap and documentation sync
    - Update `docs/roadmap.md` row 10 status, document the C1–C6 contracts in
      `backend/services/ai-matching-service/README.md` and
      `backend/services/candidate-service/README.md`, and note the `fixture`/`none`
      switches that specs 6 and 7 replace
    - Done 2026-11-15. READMEs of both services now document the routes, the
      contracts C1 to C6 (who calls whom, which guard), the local switches and what
      replaces each (`fixture` by job-service's C4, `none` by the notes contract that
      spec 6 now ships, `local` and `stub` by the providers of `infra-baseline`), and
      how to run the eval set and the cross-service test. **Deviation:** the row 10
      status in `docs/roadmap.md` stays `in progress`; it becomes `done` with task
      20, once the final checkpoint has run.
    - _Requirements: 8.3, 8.5_

- [x] 20. Final checkpoint: full stack green, local providers, no cloud
  - Ensure the backend suites for `ai-matching-service` and `candidate-service`
    (`uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy .`,
    `uv run pytest`) and the frontend suite (`npm run lint && npm run
    format:check && npm run typecheck && npm run test && npm run build`) pass
    with no cloud environment, that the eval set passes, and that the contract
    and integration tests pass. Ask the user if questions arise.
  - Done 2026-11-15, on the branch `feat/matching-and-scoring-evals` after merging
    `origin/main` (up to date). No cloud environment, local providers only.
    | | without a database (what CI runs) | with a local database |
    |---|---|---|
    | ai-matching-service | 563 passed, 166 skipped | 728 passed, 1 skipped |
    | candidate-service | 208 passed, 129 skipped | 337 passed |
    ruff, ruff format, mypy: clean in both. `alembic check`: no difference between
    models and the live schema in either. The one skipped test needs `tesseract`.
    The database run includes the eval set (19 tests), the contract tests of the
    typed clients and the cross-service flow (`CROSS_SERVICE_ADMIN_URL` set; 2
    tests). Frontend: `npm run lint` (0 errors, 1 warning in `NoteForm.tsx`, which this
    spec does not own: `react-hooks/incompatible-library`), `format:check`, `typecheck`, `test`
    (31 files, 200 tests) and `build` pass. The roadmap row 10 is now `done`.
    Not covered by CI: every `integration` test and the cross-service flow need a
    database; adding a `pgvector/pgvector:pg17` service to the backend job would
    change that (a workflow change outside this spec).
  - _Requirements: 8.2, 8.7_

## Notes

- **For task 15 (from frontend task 18.1, merged 2026-11-13).** The admin
  candidate record page calls `GET /admin/candidates/{record_id}/matches`,
  which returns `MatchAdmin[]` with `job` set (design.md, Pydantic schemas).
  This endpoint is not in task 15's list yet; the router task must add it,
  HL_Admin only, eligible candidate only.
- **For task 15 (found in task 8, settled in task 10).** Requirement 6.3: an
  AI-usable note may be cited as Evidence only in HL_Admin-facing output. Task
  10 stores a separate Candidate explanation built without notes and serves it
  through `MatchSelf`. The Candidate routes must return only `MatchSelf` /
  `NotConfirmedOut`, never a `MatchAdmin`, and should run `is_self_safe` on the
  payload.
- **Follow-up 2026-11-20: C4 as job-service publishes it.** After specs 7 to 9 landed,
  the cross-service check found that job-service's Job_Read_Contract v1
  (`GET /internal/v1/jobs`, `X-Internal-Api-Key`, `id`, `is_remote`, `revision`,
  `is_open`, no `updated_since`) is not the C4 shape task 6.2 was written against.
  `design.md` is updated (revision 2026-11-20) and `HttpJobClient` now adapts the contract
  (`JobContractRead` to `JobRead`; an `Open` job past its expiry date is `Closed`; a
  non-UUID id is "not found"), with the setting `JOB_SERVICE_INTERNAL_API_KEY`. The
  reconciler compares every open job on each pass instead of passing `since`, because a
  paused, closed or expired job just leaves the list. Tests: the http part of
  `tests/clients/test_jobs.py` rewritten against contract-shaped JSON (parametrised
  statuses, 401 is unavailable not "no jobs", the old invented shape is refused), a
  reconciler test for a job that leaves the open list on an incremental pass, and a third
  cross-service test with the real job-service (create, sync, score, edit and re-score,
  pause and notice). No task numbering changed.
- **Database-marked tests: executed locally, still skipped in CI (2026-11-11).**
  CI runs `uv run pytest` with no PostgreSQL service, so every `integration`
  test is skipped there. On 2026-11-11 the full suites of both services were run
  against a local PostgreSQL 17.11 with pgvector 0.8.7, with one database and
  one restricted role per service as in `docker/postgres/initdb`:
  candidate-service 258 passed, 0 skipped; ai-matching-service 95 passed, 1
  skipped (the test that needs `tesseract` absent). `0007_match_override_event`
  and `0004_matching` applied; `alembic check` reports no difference between the
  models and the live schema in either service; `0004_matching` downgrades and
  re-upgrades. The run found two defects, both in tests of task 1, not in
  application code: a stale expected head (`0006` instead of `0007`) in the
  integration migration test, and four tests that read `record.id` after a
  rollback inside the service had expired the instance. Both are fixed.
  Adding a `pgvector/pgvector:pg17` service to the CI backend job would make
  this permanent; that workflow change is not part of this spec.
- **Open design item: erasure (found 2026-11-11).** Spec 6's erasure contract
  (`POST /erasure-requests`) already passes `record_id` "for artifacts that will
  be keyed by candidate". This spec creates such artifacts (`candidate_snapshot`,
  `match_result`, `cv_guidance`, `job_shortlist`), so `ErasureService` must
  delete them for an erased record, and the audit rows (`override_log`,
  `model_invocation`) need an explicit decision. Not designed or tasked yet;
  needs an approved addition to design.md and a new task before task 19.
  Partly covered since task 9: `SnapshotSync.sync_candidate` deletes the
  snapshot, match results and guidance of a record the owner no longer returns,
  and C1 answers 404 for an erased record. What is still missing is the trigger:
  nothing calls `sync_candidate` when an erasure happens, the periodic reconcile
  lists only records that exist, and `job_shortlist`, `override_log` and
  `model_invocation` rows keep the record id.
  Update 2026-11-14 (task 14): there is now a trigger, a slow one. A full
  reconcile pass (the first after start-up and every 12th, one hour at the
  default cadence) schedules every snapshot the owner no longer lists, and the
  worker then deletes its snapshot, match results and guidance. Still open: an
  immediate trigger from `ErasureService`, and the `job_shortlist`,
  `override_log` and `model_invocation` rows.

- Spec 6 has implemented C2 (the AI_Notes_Contract); `NOTES_SOURCE_KIND=http`
  with `INTERNAL_AI_NOTES_TOKEN` switches from `NoNotesClient` once task 5.3
  lands. Spec 7 replaces `FixtureJobClient` by implementing C4 and flipping
  `JOB_SOURCE_KIND=http`. No change to scoring, search or guidance logic.
- `bedrock` implementations of `ModelClient` and `EmbeddingClient` belong to
  `infra-baseline` (spec 12); the `EMBEDDING_DIMENSION` default of 1024 matches
  Cohere embed-multilingual-v3 so no migration is needed at switch time.
